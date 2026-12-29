"""REACTO: auto-react Discord bot.

Config file (reacto_config.json):
  { "version": 2, "guilds": { "guild_id": {
        "paused":        false,        stop reacting in the whole server
        "ignored_users": ["123"],      their messages never get reactions
        "ignored_roles": ["456"],
        "channels": { "channel_thread_forum_or_category_id": {
            "emojis":   ["👍"],         added to every message
            "random":   false,         true: add one random emoji from "emojis" instead
            "modes":    {"keyword": ["🎯"]},   extra emojis per condition, any of
                                       text_only | keyword | attachments_only
            "keywords": ["hype"],      only used by keyword mode
            "cooldown": 0,             seconds between messages that get reactions
            "paused":   false
  } } } } }

The closest settings win: thread, then its channel or forum, then the category.

Commands: /reacto setup | mode | clear | list | cooldown | ignore | pause | resume | export | import

Environment:
  DISCORD_TOKEN     required
  DATA_DIR          optional, where the config and log live (default: this folder)
  PORT, HOST        optional, serve the pages in web/ (terms, privacy) on this address
  TOPGG_TOKEN       optional, sends the server count to top.gg
  DISCORD_GUILD_ID  optional, only used to remove per-server command copies that
                    older versions registered (they would show up as duplicates)
"""
import asyncio
import copy
import io
import json
import logging
import os
import random
import re
import shutil
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import timedelta
from logging.handlers import RotatingFileHandler
from typing import Iterator, List, Optional, Tuple, Union

import aiohttp
import discord
import emoji as emoji_lib
from aiohttp import web
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv

from cards import COMMAND_IDS, brand, card, raw, small

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))
DATA_DIR = os.getenv("DATA_DIR") or BASE_DIR
CONFIG_FILE = os.path.join(DATA_DIR, "reacto_config.json")

BASIC_MAX = 3
POOL_MAX = 10        # with pick_random
MODE_MAX = 2         # per mode
KEYWORDS_MAX = 25
KEYWORD_LEN_MAX = 50
IGNORED_MAX = 25     # members, and as many roles
COOLDOWN_MAX = 3600  # seconds
IMPORT_MAX_BYTES = 256 * 1024
REACTION_STAGGER = 0.35                    # seconds between reactions on one message
LATE_EMBED_WINDOW = timedelta(seconds=60)  # link previews arrive shortly after the message
PAGE_CHARS = 3600                          # /reacto list: a card holds 4000 characters
PAGE_BLOCKS = 8                            # and 40 parts, with 2 per block
SETTINGS_FILE = "reacto-settings.json"

# Annotation must be typing.Union so discord.py can turn it into a channel picker
AnyChannel = Union[discord.TextChannel, discord.Thread, discord.ForumChannel,
                   discord.CategoryChannel, discord.VoiceChannel, discord.StageChannel]

# mode -> (icon, label, description)
MODES = {
    "text_only": ("🔤", "Text Only", "Fires on messages that have text and no attachments"),
    "keyword": ("🔑", "Keyword Match", "Fires when the message contains any of your keywords"),
    "attachments_only": ("🖼️", "Attachments",
                         "Fires on messages that contain an image, video, or file"),
}

log = logging.getLogger("reacto")


def setup_logging() -> None:
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S")
    handlers = [
        logging.StreamHandler(),
        RotatingFileHandler(os.path.join(DATA_DIR, "reacto.log"),
                            maxBytes=2 * 1024 * 1024, backupCount=3, encoding="utf-8"),
    ]
    # The "discord" logger carries connection, rate-limit and event errors
    for name in ("reacto", "discord"):
        logger = logging.getLogger(name)
        logger.setLevel(logging.INFO)
        logger.propagate = False
        for handler in handlers:
            handler.setFormatter(fmt)
            logger.addHandler(handler)


# ── Emoji parsing ─────────────────────────────
_CUSTOM_EMOJI_RE = re.compile(r"<a?:\w+:(\d+)>")
_VS16 = "\ufe0f"
# Discord wants the fully-qualified form (❤️ rather than ❤)
_QUALIFIED = {
    e.replace(_VS16, ""): e
    for e, data in emoji_lib.EMOJI_DATA.items()
    if data["status"] == emoji_lib.STATUS["fully_qualified"]
}


def parse_emojis(text: str) -> Tuple[List[str], List[str]]:
    """Return (emojis, unrecognised pieces). Works with or without spaces between emojis."""
    found, invalid = [], []

    def scan_unicode(chunk: str) -> None:
        pos = 0
        leftovers = []
        for match in emoji_lib.emoji_list(chunk):
            leftovers.append(chunk[pos:match["match_start"]])
            raw = match["emoji"]
            found.append(_QUALIFIED.get(raw.replace(_VS16, ""), raw))
            pos = match["match_end"]
        leftovers.append(chunk[pos:])
        for piece in re.split(r"[\s,]+", " ".join(leftovers).replace(_VS16, "")):
            if piece:
                invalid.append(piece)

    pos = 0
    for match in _CUSTOM_EMOJI_RE.finditer(text):
        scan_unicode(text[pos:match.start()])
        found.append(match.group(0))
        pos = match.end()
    scan_unicode(text[pos:])
    return list(dict.fromkeys(found)), invalid


def custom_emoji_id(emoji_str: str) -> Optional[int]:
    match = _CUSTOM_EMOJI_RE.fullmatch(emoji_str)
    return int(match.group(1)) if match else None


# ── Keywords ──────────────────────────────────
def parse_keywords(text: str) -> List[str]:
    """Split on spaces/commas, keeping "quoted phrases" together. Apostrophes are plain text."""
    text = re.sub("[“”„]", '"', text).replace("’", "'")
    words = (a or b for a, b in re.findall(r'"([^"]*)"|([^\s,"]+)', text))
    cleaned = (" ".join(w.split()).casefold() for w in words)
    return list(dict.fromkeys(w for w in cleaned if w))


def keyword_hit(content: str, keywords: List[str]) -> bool:
    content = content.replace("’", "'").casefold()
    # Lookarounds instead of \b so keywords like "c++" or "🔥" match too
    return any(re.search(rf"(?<!\w){re.escape(kw)}(?!\w)", content) for kw in keywords)


# ── Config ────────────────────────────────────
def clean_entry(raw: object) -> Optional[dict]:
    """Return a well-formed channel entry, upgrading older formats. None if unusable."""
    if isinstance(raw, list):  # first format: just the emojis
        raw = {"emojis": raw}
    if not isinstance(raw, dict):
        return None

    def strings(value: object) -> List[str]:
        return [x for x in value if isinstance(x, str) and x] if isinstance(value, list) else []

    modes = raw.get("modes")
    if not isinstance(modes, dict):  # second format: a single mode
        modes = {raw["mode"]: raw.get("mode_emojis")} if isinstance(raw.get("mode"), str) else {}
    cooldown = raw.get("cooldown")
    return {
        "emojis": strings(raw.get("emojis")),
        "random": raw.get("random") is True,
        "modes": {m: strings(modes[m]) for m in MODES if m in modes and strings(modes[m])},
        "keywords": [k.casefold() for k in strings(raw.get("keywords"))],
        "cooldown": min(max(cooldown, 0), COOLDOWN_MAX) if type(cooldown) is int else 0,
        "paused": raw.get("paused") is True,
    }


def is_id(value: object) -> bool:
    return isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 20


def clean_guild(raw: object) -> Tuple[dict, int]:
    """Return (well-formed server settings, number of unusable entries dropped)."""
    if not isinstance(raw, dict):
        return clean_guild({})[0], 1

    def ids(key: str) -> List[str]:
        value = raw.get(key)
        return [x for x in value if is_id(x)] if isinstance(value, list) else []

    channels = raw.get("channels", {})
    if not isinstance(channels, dict):
        channels = {"": None}
    cleaned = {ck: clean_entry(value) for ck, value in channels.items()}
    kept = {ck: entry for ck, entry in cleaned.items() if entry and is_id(ck)}
    guild = {"paused": raw.get("paused") is True, "ignored_users": ids("ignored_users"),
             "ignored_roles": ids("ignored_roles"), "channels": kept}
    return guild, len(cleaned) - len(kept)


def _backup_config() -> None:
    backup = f"{CONFIG_FILE}.{time.strftime('%Y%m%d-%H%M%S')}.bak"
    shutil.copy2(CONFIG_FILE, backup)
    log.warning("Original config kept at %s", backup)


def load_config() -> dict:
    """Load and clean the config. An unreadable file raises, so it is never overwritten."""
    if not os.path.exists(CONFIG_FILE):
        return {}
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError("top level is not an object")
    except ValueError as exc:  # includes JSONDecodeError and UnicodeDecodeError
        log.error("Config is corrupt (%s), starting fresh.", exc)
        _backup_config()
        return {}

    old_format = raw.get("version") != 2
    if old_format:
        guilds = {gk: {"channels": channels} for gk, channels in raw.items()}
    else:
        guilds = raw["guilds"] if isinstance(raw.get("guilds"), dict) else {}
    cfg, dropped = {}, 0
    for gk, value in guilds.items():
        cfg[gk], bad = clean_guild(value)
        dropped += bad
    if dropped:
        log.warning("Ignored %d corrupt config entries.", dropped)
    if dropped or old_format:
        _backup_config()
        save_config(cfg)
    return cfg


def save_config(cfg: dict) -> None:
    """Atomic write. Raises OSError on failure so callers never report a false success."""
    fd, tmp_path = tempfile.mkstemp(dir=DATA_DIR, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"version": 2, "guilds": cfg}, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, CONFIG_FILE)
    except BaseException:
        os.unlink(tmp_path)
        raise


config: dict = {}  # guild ID -> server settings


@contextmanager
def editing(guild_id: int) -> Iterator[dict]:
    """Edit a copy of a server's settings. Memory changes only if the save worked."""
    global config
    gk = str(guild_id)
    guild = copy.deepcopy(config.get(gk)) or clean_guild({})[0]
    yield guild
    guild["channels"] = {ck: e for ck, e in guild["channels"].items()
                         if e["emojis"] or e["modes"] or e["paused"]}
    new = {**config, gk: guild}
    if guild == clean_guild({})[0]:
        del new[gk]
    save_config(new)
    config = new


def get_entry(guild_id: int, channel_id: int) -> Optional[dict]:
    return config.get(str(guild_id), {}).get("channels", {}).get(str(channel_id))


def set_entry(guild_id: int, channel_id: int, entry: Optional[dict]) -> None:
    """Store an entry. None, or one with nothing to do, deletes it."""
    with editing(guild_id) as guild:
        if entry:
            guild["channels"][str(channel_id)] = entry
        else:
            guild["channels"].pop(str(channel_id), None)


def find_entry(guild_id: int, channel: discord.abc.Snowflake) -> Optional[dict]:
    """The settings that apply to a channel: its own, or inherited from its parent or category."""
    ids = [channel.id]
    if isinstance(channel, discord.Thread):
        ids.append(channel.parent_id)
        channel = channel.parent
    ids.append(getattr(channel, "category_id", None))
    return next((e for e in (get_entry(guild_id, i) for i in ids if i) if e), None)


# ── Deciding what to react with ───────────────
def has_media(msg: discord.Message) -> bool:
    for part in (msg, *msg.message_snapshots):  # snapshots = forwarded messages
        if part.attachments or any(e.image or e.thumbnail or e.video for e in part.embeds):
            return True
    return False


def mode_triggered(msg: discord.Message, mode: str, entry: dict) -> bool:
    if mode == "text_only":
        # Link previews are ignored on purpose: they load late, so counting them is random
        return bool(msg.content.strip()) and not msg.attachments
    if mode == "keyword":
        return keyword_hit(msg.content, entry["keywords"])
    return has_media(msg)


def reactions_for(msg: discord.Message, entry: dict) -> List[str]:
    emojis = list(entry["emojis"])
    if entry["random"] and emojis:
        emojis = [random.choice(emojis)]
    for mode, mode_emojis in entry["modes"].items():
        if mode_triggered(msg, mode, entry):
            emojis += mode_emojis
    return list(dict.fromkeys(emojis))


# ── Web pages (terms and privacy, which Discord requires) ──
PAGES = {"/": "index.html", "/terms/": "terms.html", "/privacy/": "privacy.html", "/style.css": "style.css"}


async def start_web(host: str, port: int) -> web.AppRunner:
    def page(filename: str):
        async def handler(_: web.Request) -> web.FileResponse:
            return web.FileResponse(os.path.join(BASE_DIR, "web", filename))
        return handler

    # /terms and /privacy redirect to the address with the slash
    app = web.Application(middlewares=[web.normalize_path_middleware()])
    app.add_routes([web.get(path, page(filename)) for path, filename in PAGES.items()])
    app.add_routes([web.static("/topgg", os.path.join(BASE_DIR, "web", "topgg"))])  # pictures for the bot lists

    async def allow_topgg(request: web.Request, response: web.StreamResponse) -> None:
        if request.path.startswith("/topgg/"):  # top.gg's edit page reads its text from here
            response.headers["Access-Control-Allow-Origin"] = "https://top.gg"

    app.on_response_prepare.append(allow_topgg)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, host, port).start()
    log.info("Web pages served on %s:%d", host, port)
    return runner


# ── Server count on top.gg ────────────────────
async def send_count(http: aiohttp.ClientSession, token: str, bot_id: int, count: int) -> List[int]:
    """Returns the status of each request. The public page still shows the count sent to the older address."""
    body, statuses = {"server_count": count}, []
    async with http.patch("https://top.gg/api/v1/projects/@me/metrics", json=body,
                          headers={"Authorization": f"Bearer {token}"}) as res:
        statuses.append(res.status)
    async with http.post(f"https://top.gg/api/bots/{bot_id}/stats", json=body,
                         headers={"Authorization": token}) as res:
        statuses.append(res.status)
    return statuses


# ── Bot ───────────────────────────────────────
class Reacto(discord.Client):
    def __init__(self) -> None:
        intents = discord.Intents.none()
        intents.guilds = True
        intents.guild_messages = True
        intents.message_content = True  # must also be enabled in the Developer Portal
        intents.emojis_and_stickers = True
        super().__init__(intents=intents, max_messages=None,
                         allowed_mentions=discord.AllowedMentions.none())
        self.tree = app_commands.CommandTree(self)
        self.last_reacted = {}  # channel ID -> (time, message ID), for cooldowns
        self.sent_count = None  # the last server count top.gg accepted

    async def setup_hook(self) -> None:
        self.add_dynamic_items(CardButton)  # buttons keep working after a restart
        port = os.getenv("PORT", "")
        if port.isdigit():
            await start_web(os.getenv("HOST") or "127.0.0.1", int(port))
        try:
            COMMAND_IDS.update({c.name: c.id for c in await self.tree.sync()})  # makes them clickable in cards
            log.info("Slash commands synced.")
            old_guild = os.getenv("DISCORD_GUILD_ID", "").strip()
            if old_guild.isdigit():
                await self.tree.sync(guild=discord.Object(id=int(old_guild)))
        except discord.HTTPException as exc:
            log.error("Failed to sync slash commands (retries on next restart): %s", exc)

    async def on_ready(self) -> None:
        log.info("Reacto online as %s in %d server(s), %d channel(s) configured.",
                 self.user, len(self.guilds), sum(len(g["channels"]) for g in config.values()))

        if os.getenv("TOPGG_TOKEN", "").strip() and not self.share_count.is_running():
            self.share_count.start()

    @tasks.loop(minutes=30)
    async def share_count(self) -> None:
        count = len(self.guilds)
        if not self.is_ready() or not count or count == self.sent_count:
            return
        try:
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as http:
                statuses = await send_count(http, os.getenv("TOPGG_TOKEN", "").strip(), self.user.id, count)
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.warning("Couldn't reach top.gg (tries again later): %s", type(exc).__name__)
            return
        if all(status < 300 for status in statuses):
            self.sent_count = count
            log.info("Sent the server count to top.gg: %d", count)
        else:
            log.warning("top.gg refused the server count (tries again later): %s", statuses)

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        if str(guild.id) in config:
            with editing(guild.id) as settings:
                settings.update(clean_guild({})[0])
            log.info("Removed config for server %s, which I'm no longer in.", guild.id)

    async def on_guild_channel_delete(self, channel: discord.abc.GuildChannel) -> None:
        if get_entry(channel.guild.id, channel.id):
            set_entry(channel.guild.id, channel.id, None)

    async def on_raw_thread_delete(self, payload: discord.RawThreadDeleteEvent) -> None:
        if get_entry(payload.guild_id, payload.thread_id):
            set_entry(payload.guild_id, payload.thread_id, None)

    async def on_guild_role_delete(self, role: discord.Role) -> None:
        if str(role.id) in config.get(str(role.guild.id), {}).get("ignored_roles", []):
            with editing(role.guild.id) as settings:
                settings["ignored_roles"].remove(str(role.id))

    async def on_message(self, msg: discord.Message) -> None:
        entry = self._entry_for(msg)
        if entry:
            await self._react_after_cooldown(msg, entry, reactions_for(msg, entry))

    async def on_raw_message_edit(self, payload: discord.RawMessageUpdateEvent) -> None:
        """Catch image/video link previews, which Discord adds just after the message is sent."""
        msg = payload.message
        if (msg.embeds and not msg.attachments and has_media(msg)
                and discord.utils.utcnow() - msg.created_at < LATE_EMBED_WINDOW):
            entry = self._entry_for(msg)
            if entry:
                await self._react_after_cooldown(msg, entry, entry["modes"].get("attachments_only", []))

    @staticmethod
    def _entry_for(msg: discord.Message) -> Optional[dict]:
        """The settings to use for a message, or None if it should not get reactions."""
        if msg.author.bot or not msg.guild:
            return None
        if msg.type not in (discord.MessageType.default, discord.MessageType.reply):
            return None
        settings = config.get(str(msg.guild.id))
        if not settings or settings["paused"] or str(msg.author.id) in settings["ignored_users"]:
            return None
        if any(str(role.id) in settings["ignored_roles"] for role in getattr(msg.author, "roles", [])):
            return None
        entry = find_entry(msg.guild.id, msg.channel)
        if not entry or entry["paused"]:
            return None
        # Checking first avoids a failed request for every message in channels I can't react in
        if msg.guild.me is None or (isinstance(msg.channel, discord.Thread) and not msg.channel.parent):
            return None
        perms = msg.channel.permissions_for(msg.guild.me)
        return entry if perms.add_reactions and perms.read_message_history else None

    async def _react_after_cooldown(self, msg: discord.Message, entry: dict, emojis: List[str]) -> None:
        if not emojis:
            return
        if entry["cooldown"]:
            when, msg_id = self.last_reacted.get(msg.channel.id, (float("-inf"), None))
            now = time.monotonic()
            if msg_id != msg.id:  # a late link preview belongs to a message already let through
                if now - when < entry["cooldown"]:
                    return
                self.last_reacted[msg.channel.id] = (now, msg.id)
        await self.react(msg, emojis)

    async def react(self, msg: discord.Message, emojis: List[str]) -> None:
        for i, emoji_str in enumerate(emojis):
            if i:
                await asyncio.sleep(REACTION_STAGGER)
            try:
                await msg.add_reaction(emoji_str)
            except discord.Forbidden as exc:
                # Missing permission, or the author blocked the bot: the rest would fail too
                log.warning("Can't react in channel %s: %s", msg.channel.id, exc.text)
                return
            except discord.NotFound as exc:
                if exc.code == 10014:  # this emoji was deleted; others may still work
                    log.warning("Emoji %s no longer exists (channel %s).", emoji_str, msg.channel.id)
                    continue
                return  # message was deleted
            except discord.HTTPException as exc:
                log.warning("Reaction %s failed in channel %s: %s", emoji_str, msg.channel.id, exc)


bot = Reacto()


# ── Command helpers ───────────────────────────
class UserError(app_commands.AppCommandError):
    """An error whose text is shown to the user."""


@bot.tree.error
async def on_command_error(interaction: discord.Interaction, error: Exception) -> None:
    """Tell the user what went wrong. Used by the commands and the buttons."""
    if isinstance(error, UserError):
        text = f"❌ {error}"
    elif isinstance(error, app_commands.TransformerError):
        text = ("❌ I can't access that channel or thread. Check that I can view it. "
                "If it's an archived thread, send a message in it first.")
    elif isinstance(getattr(error, "original", error), OSError):
        log.error("Could not save config", exc_info=error)
        text = "❌ I couldn't save that change, so nothing was changed. Check the bot's log."
    else:
        log.error("Command failed", exc_info=error)
        text = "❌ Something went wrong. Check the bot's log."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(view=small(text), ephemeral=True)
        else:
            await interaction.response.send_message(view=small(text), ephemeral=True)
    except discord.HTTPException as exc:
        log.warning("Could not deliver an error message: %s", exc)


def read_emojis(text: str, limit: int) -> List[str]:
    """Parse a command's emoji field, raising UserError if anything is wrong with it."""
    emojis, invalid = parse_emojis(text)
    if invalid:
        shown = " ".join(raw(f"`{x[:30].replace('`', '')}`") for x in invalid[:5])
        raise UserError(f"These don't look like emojis: {shown}")
    if not emojis:
        raise UserError("You need at least **1** emoji.")
    if len(emojis) > limit:
        raise UserError(f"Max **{limit}** emojis here. You gave {len(emojis)}.")
    for e in emojis:
        eid = custom_emoji_id(e)
        if eid is not None and bot.get_emoji(eid) is None:
            raise UserError(f"I can't use {e} because I'm not in the server it belongs to.")
    return emojis


def check_permissions(channel: AnyChannel, guild: discord.Guild, emojis: List[str]) -> None:
    if guild.me is None:
        raise UserError("I'm not fully added to this server. Re-invite me with the `bot` scope.")
    perms = channel.permissions_for(guild.me)
    needed = {
        "View Channel": perms.view_channel,
        "Read Message History": perms.read_message_history,
        "Add Reactions": perms.add_reactions,
    }
    custom = [bot.get_emoji(eid) for eid in map(custom_emoji_id, emojis) if eid is not None]
    if any(e and e.guild_id != guild.id for e in custom):
        needed["Use External Emojis"] = perms.use_external_emojis
    missing = [name for name, ok in needed.items() if not ok]
    if missing:
        raise UserError(f"I'm missing permissions in {channel.mention}: **{', '.join(missing)}**.")


def check_keywords(keywords: List[str]) -> None:
    if len(keywords) > KEYWORDS_MAX:
        raise UserError(f"Max **{KEYWORDS_MAX}** keywords. You gave {len(keywords)}.")
    if any(len(k) > KEYWORD_LEN_MAX for k in keywords):
        raise UserError(f"Each keyword can be at most **{KEYWORD_LEN_MAX}** characters.")


def new_entry(guild_id: int, channel_id: int) -> dict:
    """An editable copy of the current entry, or a blank one."""
    return copy.deepcopy(get_entry(guild_id, channel_id)) or clean_entry({})


def describe_mode(mode: str) -> str:
    icon, label, _ = MODES[mode]
    return f"{icon} **{label}**"


def show_keywords(keywords: List[str]) -> str:
    return raw(", ".join(f"`{k}`" for k in keywords))


def show_emojis(emojis: List[str]) -> str:
    return raw(" ".join(emojis))


def notes(guild_id: int, channel: AnyChannel, entry: dict) -> List[str]:
    """What else to know about a setting: what it reaches, and whether it's paused."""
    lines = []
    if coverage(channel):
        lines.append(coverage(channel))
    if config.get(str(guild_id), {}).get("paused"):
        lines.append("⏸️ The whole server is paused. Use `/reacto resume` to start reacting.")
    elif entry["paused"]:
        lines.append("⏸️ This is still paused. Use `/reacto resume` on it to start reacting.")
    return lines


def coverage(channel: AnyChannel) -> str:
    """Say what else a setting reaches, because threads and channels inherit."""
    if isinstance(channel, discord.CategoryChannel):
        return "📁 This covers every channel in the category that has no settings of its own."
    if isinstance(channel, discord.ForumChannel):
        return "💬 This covers every post in the forum that has no settings of its own."
    return ""


def settings_file(guild_id: int) -> discord.File:
    settings = config.get(str(guild_id)) or clean_guild({})[0]
    data = json.dumps({"server_id": str(guild_id), **settings}, indent=2, ensure_ascii=False)
    return discord.File(io.BytesIO(data.encode("utf-8")), filename=SETTINGS_FILE)


# ── Buttons ───────────────────────────────────
class CardButton(discord.ui.DynamicItem[discord.ui.Button],
                 template=r"reacto:(?P<action>list|pause|resume|listpause|listresume):(?P<arg>[0-9]{1,20})"):
    """A button whose ID says what it does, so it works after a restart. It updates its own card.

    Every card is a private reply to someone who may use the commands, so only they can press it.
    arg: the page for list actions, otherwise the channel ID (0 = whole server).
    """

    def __init__(self, action: str, arg: int, label: str = "Button", icon: Optional[str] = None,
                 style: discord.ButtonStyle = discord.ButtonStyle.secondary, disabled: bool = False) -> None:
        super().__init__(discord.ui.Button(label=label, emoji=icon, style=style, disabled=disabled,
                                           custom_id=f"reacto:{action}:{arg}"))
        self.action, self.arg = action, arg

    @classmethod
    async def from_custom_id(cls, interaction: discord.Interaction, item: discord.ui.Item,
                             match: "re.Match[str]") -> "CardButton":
        return cls(match["action"], int(match["arg"]))

    async def callback(self, interaction: discord.Interaction) -> None:
        try:
            view = self.press(interaction.guild)
            await interaction.response.edit_message(view=view)
        except Exception as exc:
            await on_command_error(interaction, exc)

    def press(self, guild: discord.Guild) -> discord.ui.LayoutView:
        if self.action in ("pause", "resume"):
            return change_pause(guild.id, self.arg, self.action == "pause", guild.get_channel_or_thread(self.arg))
        if self.action != "list":
            with editing(guild.id) as settings:
                settings["paused"] = self.action == "listpause"
        return list_card(guild, self.arg)


def pause_button(paused: bool, arg: int, prefix: str = "", where: str = "") -> CardButton:
    """Resume when paused, otherwise Pause."""
    if paused:
        return CardButton(prefix + "resume", arg, "Resume" + where, "▶️", discord.ButtonStyle.primary)
    return CardButton(prefix + "pause", arg, "Pause" + where, "⏸️")


# ── Commands ──────────────────────────────────
reacto = app_commands.Group(
    name="reacto",
    description="⚡ Reacto auto-reaction manager",
    default_permissions=discord.Permissions(manage_channels=True),
    guild_only=True,
)
bot.tree.add_command(reacto)


@reacto.command(name="setup", description="Set the emojis added to every message in a channel")
@app_commands.describe(
    channel="Channel, thread, forum or whole category",
    emojis="1-3 emojis, e.g. 👍 🔥 😂 (up to 10 with pick_random)",
    pick_random="Add one random emoji from your list instead of all of them",
)
async def r_setup(interaction: discord.Interaction, channel: AnyChannel, emojis: str,
                  pick_random: bool = False) -> None:
    parsed = read_emojis(emojis, POOL_MAX if pick_random else BASIC_MAX)
    check_permissions(channel, interaction.guild, parsed)

    entry = new_entry(interaction.guild_id, channel.id)
    entry.update(emojis=parsed, random=pick_random)
    set_entry(interaction.guild_id, channel.id, entry)

    lines = [f"Every message gets {'one random emoji from ' if pick_random else ''}{show_emojis(parsed)}"]
    fields = [("Where", channel.mention)]
    if entry["modes"]:
        fields.append(("Also active", ", ".join(map(describe_mode, entry["modes"]))))
    await interaction.response.send_message(view=card(
        "⚡ Reactions set up", "\n".join(lines + notes(interaction.guild_id, channel, entry)), fields=fields,
        footer="" if entry["modes"] else "Optional: `/reacto mode` adds reactions only for some messages"),
        ephemeral=True)


@reacto.command(name="mode", description="Add extra reactions when a condition is met. A channel can have several modes")
@app_commands.describe(
    channel="Channel, thread, forum or whole category",
    mode="Condition to add or change",
    emojis="1-2 emojis for this mode. Leave empty to keep its current emojis",
    keywords='Keyword mode only. Quote phrases, e.g. hype "good morning". Leave empty to keep current',
)
@app_commands.choices(mode=[
    app_commands.Choice(name="🔤 Text Only: text messages with no attachments", value="text_only"),
    app_commands.Choice(name="🔑 Keyword Match: message contains a keyword", value="keyword"),
    app_commands.Choice(name="🖼️ Attachments: images, videos, or files", value="attachments_only"),
])
async def r_mode(interaction: discord.Interaction, channel: AnyChannel,
                 mode: app_commands.Choice[str], emojis: Optional[str] = None,
                 keywords: Optional[str] = None) -> None:
    entry = new_entry(interaction.guild_id, channel.id)
    if emojis:
        entry["modes"][mode.value] = read_emojis(emojis, MODE_MAX)
    if mode.value not in entry["modes"]:
        raise UserError("Give at least **1** emoji for this mode.")

    if keywords and mode.value != "keyword":
        raise UserError("`keywords` only works with **Keyword Match** mode.")
    if keywords:
        entry["keywords"] = parse_keywords(keywords)
        check_keywords(entry["keywords"])
    if mode.value == "keyword" and not entry["keywords"]:
        raise UserError('Keyword mode needs at least **1** keyword, e.g. `hype clip "good morning"`')

    mode_emojis = entry["modes"][mode.value]
    check_permissions(channel, interaction.guild, mode_emojis)
    set_entry(interaction.guild_id, channel.id, entry)

    icon, label, description = MODES[mode.value]
    fields = [("Where", channel.mention), ("Emojis", show_emojis(mode_emojis))]
    if mode.value == "keyword":
        fields.append(("Keywords", show_keywords(entry["keywords"])))
    others = [describe_mode(m) for m in entry["modes"] if m != mode.value]
    if others:
        fields.append(("Also active", ", ".join(others)))
    await interaction.response.send_message(view=card(
        f"{icon} {label} mode set", "\n".join([description] + notes(interaction.guild_id, channel, entry)),
        fields=fields), ephemeral=True)


@reacto.command(name="clear", description="Remove Reacto settings from a channel")
@app_commands.describe(channel="Channel, thread, forum or category to clear",
                       what="What to remove (default: everything)")
@app_commands.choices(what=[
    app_commands.Choice(name="Everything", value="all"),
    app_commands.Choice(name="Only the every-message emojis", value="basic"),
    app_commands.Choice(name="All modes", value="modes"),
    app_commands.Choice(name="Only Text Only mode", value="text_only"),
    app_commands.Choice(name="Only Keyword Match mode", value="keyword"),
    app_commands.Choice(name="Only Attachments mode", value="attachments_only"),
])
async def r_clear(interaction: discord.Interaction, channel: AnyChannel,
                  what: Optional[app_commands.Choice[str]] = None) -> None:
    entry = new_entry(interaction.guild_id, channel.id)
    if not get_entry(interaction.guild_id, channel.id):
        raise UserError(f"{channel.mention} has no settings of its own.")
    part = what.value if what else "all"
    if part == "all":
        entry = None
    elif part == "basic":
        entry.update(emojis=[], random=False)
    elif part == "modes":
        entry.update(modes={}, keywords=[])
    elif entry["modes"].pop(part, None) is None:
        raise UserError(f"{describe_mode(part)} mode isn't set for {channel.mention}.")
    elif part == "keyword":
        entry["keywords"] = []
    set_entry(interaction.guild_id, channel.id, entry)
    label = {"all": "All settings", "basic": "Every-message emojis", "modes": "All modes"}.get(part)
    await interaction.response.send_message(view=small(
        f"🧹 **{label or MODES[part][1] + ' mode'}** cleared for {channel.mention}."), ephemeral=True)


@reacto.command(name="cooldown", description="Limit how often a busy channel gets reactions")
@app_commands.describe(channel="Channel, thread, forum or category that is already set up",
                       seconds="Wait this long after reacting to a message (0 = no limit)")
async def r_cooldown(interaction: discord.Interaction, channel: AnyChannel,
                     seconds: app_commands.Range[int, 0, COOLDOWN_MAX]) -> None:
    entry = new_entry(interaction.guild_id, channel.id)
    if not entry["emojis"] and not entry["modes"]:
        raise UserError(f"{channel.mention} has no settings of its own yet. Use `/reacto setup` first.")
    entry["cooldown"] = seconds
    set_entry(interaction.guild_id, channel.id, entry)
    text = (f"⏱️ After reacting in {channel.mention}, I'll skip new messages for **{seconds}** seconds."
            if seconds else f"⏱️ No cooldown in {channel.mention} any more.")
    if seconds and coverage(channel):
        text += " Each channel or thread inside it has its own timer."
    await interaction.response.send_message(view=small(text), ephemeral=True)


@reacto.command(name="ignore", description="Stop reacting to a member or role. Use it again to undo")
@app_commands.describe(target="Member or role to ignore in the whole server")
async def r_ignore(interaction: discord.Interaction,
                   target: Union[discord.Member, discord.User, discord.Role]) -> None:
    is_role = isinstance(target, discord.Role)
    if is_role and target.is_default():
        raise UserError("That's everyone. Use `/reacto pause` to stop reacting in the whole server.")
    with editing(interaction.guild_id) as settings:
        ignored = settings["ignored_roles" if is_role else "ignored_users"]
        key = str(target.id)
        if key in ignored:
            ignored.remove(key)
            text = f"✅ I'll react to {target.mention} again."
        elif len(ignored) >= IGNORED_MAX:
            raise UserError(f"You can ignore up to **{IGNORED_MAX}** {'roles' if is_role else 'members'}.")
        else:
            ignored.append(key)
            text = f"🔇 I won't react to {target.mention} any more. Run this again to undo it."
    await interaction.response.send_message(view=small(text), ephemeral=True)


def change_pause(guild_id: int, channel_id: int, paused: bool,
                 channel: Optional[AnyChannel] = None) -> discord.ui.LayoutView:
    """Pause or resume a channel (0 = the whole server) and return the card that says so."""
    where = f"<#{channel_id}>" if channel_id else "the whole server"
    if channel_id:
        entry = new_entry(guild_id, channel_id)
        unchanged = entry["paused"] == paused
    else:
        unchanged = config.get(str(guild_id), {}).get("paused", False) == paused
    if unchanged:
        inherited = find_entry(guild_id, channel) if channel else None
        if not paused and inherited and inherited["paused"]:
            raise UserError(f"{where} is paused through its category or parent channel. Resume that instead.")
        raise UserError(f"Reactions {'are already' if paused else 'are not'} paused in {where}.")
    if channel_id:
        entry["paused"] = paused
        set_entry(guild_id, channel_id, entry)
    else:
        with editing(guild_id) as settings:
            settings["paused"] = paused
    title = "⏸️ Reactions paused" if paused else "▶️ Reactions are on"
    text = f"Paused in {where}. Your settings are kept." if paused else f"I'm reacting again in {where}."
    if channel_id and not paused and config.get(str(guild_id), {}).get("paused"):
        text = f"{where} isn't paused any more.\n⚠️ The whole server still is. Run `/reacto resume` without a channel too."
    return card(title, text, rows=[[pause_button(paused, channel_id)]])


async def set_paused(interaction: discord.Interaction, channel: Optional[AnyChannel], paused: bool) -> None:
    view = change_pause(interaction.guild_id, channel.id if channel else 0, paused, channel)
    await interaction.response.send_message(view=view, ephemeral=True)


@reacto.command(name="pause", description="Stop reacting for now, without losing any settings")
@app_commands.describe(channel="Leave empty for the whole server. Can also exclude one channel from its category")
async def r_pause(interaction: discord.Interaction, channel: Optional[AnyChannel] = None) -> None:
    await set_paused(interaction, channel, True)


@reacto.command(name="resume", description="Start reacting again after a pause")
@app_commands.describe(channel="Leave empty for the whole server")
async def r_resume(interaction: discord.Interaction, channel: Optional[AnyChannel] = None) -> None:
    await set_paused(interaction, channel, False)


@reacto.command(name="export", description="Get a backup file of this server's Reacto settings")
async def r_export(interaction: discord.Interaction) -> None:
    if str(interaction.guild_id) not in config:
        raise UserError("Nothing is set up on this server yet.")
    await interaction.response.send_message(
        view=card("💾 Settings backup", "Keep this file. `/reacto import` puts these settings back.",
                  file=SETTINGS_FILE),
        file=settings_file(interaction.guild_id), ephemeral=True)


def read_import(data: bytes, guild: discord.Guild) -> Tuple[dict, int]:
    """Check a backup file. Returns (settings, number of channels skipped)."""
    try:
        raw = json.loads(data)
    except (ValueError, RecursionError):
        raise UserError("That file isn't a Reacto backup.") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("channels"), dict):
        raise UserError("That file isn't a Reacto backup.")
    settings, skipped = clean_guild(raw)
    for entry in settings["channels"].values():
        if entry["emojis"]:
            entry["emojis"] = read_emojis(" ".join(entry["emojis"]), POOL_MAX if entry["random"] else BASIC_MAX)
        entry["modes"] = {m: read_emojis(" ".join(e), MODE_MAX) for m, e in entry["modes"].items()}
        check_keywords(entry["keywords"])
    if max(len(settings["ignored_users"]), len(settings["ignored_roles"])) > IGNORED_MAX:
        raise UserError(f"That file ignores more than **{IGNORED_MAX}** members or roles.")
    here = {ck: e for ck, e in settings["channels"].items() if guild.get_channel_or_thread(int(ck))}
    skipped += len(settings["channels"]) - len(here)
    settings["channels"] = here
    return settings, skipped


@reacto.command(name="import", description="Replace this server's Reacto settings with a backup file")
@app_commands.describe(file="The reacto-settings.json file from /reacto export")
async def r_import(interaction: discord.Interaction, file: discord.Attachment) -> None:
    if file.size > IMPORT_MAX_BYTES:
        raise UserError("That file is too big to be a Reacto backup.")
    await interaction.response.defer(ephemeral=True)
    imported, skipped = read_import(await file.read(), interaction.guild)
    previous = settings_file(interaction.guild_id)
    with editing(interaction.guild_id) as settings:
        settings.update(imported)
    text = f"Settings are back for **{len(imported['channels'])}** channel(s)."
    if skipped:
        text += f" Skipped {skipped} that no longer exist here or were damaged."
    await interaction.followup.send(
        view=card("📥 Settings restored", text, file=SETTINGS_FILE,
                  footer="This file has the settings that were replaced, in case you want them back"),
        file=previous, ephemeral=True)


def describe_entry(guild: discord.Guild, ck: str, entry: dict) -> str:
    channel = guild.get_channel_or_thread(int(ck))
    if channel is None:
        title = f"**<#{ck}>** (archived or deleted, ID {ck})"
    elif isinstance(channel, discord.CategoryChannel):
        title = f"📁 {raw(f'**{discord.utils.escape_markdown(channel.name)}**')} (whole category)"
    else:
        title = f"**<#{ck}>**"
    lines = [title + (" ⏸️ Paused" if entry["paused"] else "")]
    if entry["emojis"]:
        lines.append(f"{'🎲 One random of' if entry['random'] else '⚡ Every message'} · {show_emojis(entry['emojis'])}")
    for mode, emojis in entry["modes"].items():
        lines.append(f"{describe_mode(mode)} · {show_emojis(emojis)}"
                     + (f" for {show_keywords(entry['keywords'])}" if mode == "keyword" else ""))
    if entry["cooldown"]:
        lines.append(f"⏱️ Cooldown · {entry['cooldown']} seconds")
    return "\n".join(lines)


def list_pages(guild: discord.Guild) -> List[List[str]]:
    """Describe the server's settings, as pages of blocks that fit on one card."""
    settings = config.get(str(guild.id))
    if not settings:
        return []
    blocks = []
    if settings["paused"]:
        blocks.append("⏸️ **Paused in the whole server**")
    ignored = [f"<@&{i}>" for i in settings["ignored_roles"]] + [f"<@{i}>" for i in settings["ignored_users"]]
    if ignored:
        blocks.append("🔇 **Ignoring** · " + " ".join(ignored))
    blocks += [describe_entry(guild, ck, entry) for ck, entry in settings["channels"].items()]

    pages: List[List[str]] = []
    room = 0
    for block in blocks:
        size = len(brand(block))
        if not pages or size > room or len(pages[-1]) == PAGE_BLOCKS:
            pages.append([])
            room = PAGE_CHARS
        pages[-1].append(block)
        room -= size
    return pages


def list_card(guild: discord.Guild, page: int = 0) -> discord.ui.LayoutView:
    pages = list_pages(guild)
    if not pages:
        return card("📭 Nothing set up yet", "Use `/reacto setup` to pick a channel and its emojis.")
    page = min(page, len(pages) - 1)
    buttons = []
    if len(pages) > 1:
        buttons += [CardButton("list", max(page - 1, 0), "Back", "⬅️", disabled=page == 0),
                    CardButton("list", page + 1, "Next", "➡️", disabled=page == len(pages) - 1)]
    buttons.append(pause_button(config[str(guild.id)]["paused"], page, "list", " server"))
    return card("🎛️ Reacto settings", sections=[("", block) for block in pages[page]],
                footer=f"Page {page + 1} of {len(pages)}" if len(pages) > 1 else "", rows=[buttons])


@reacto.command(name="list", description="Show all Reacto settings for this server")
async def r_list(interaction: discord.Interaction) -> None:
    await interaction.response.send_message(view=list_card(interaction.guild), ephemeral=True)


# ── Run ───────────────────────────────────────
def main() -> int:
    global config
    os.makedirs(DATA_DIR, exist_ok=True)
    setup_logging()
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        log.critical("DISCORD_TOKEN is not set. Put it in the .env file.")
        return 1
    config = load_config()
    try:
        bot.run(token, log_handler=None)  # logging is configured above
    except discord.LoginFailure:
        log.critical("Discord rejected the token. Reset it in the Developer Portal and update .env.")
        return 1
    except discord.PrivilegedIntentsRequired:
        log.critical("Turn on 'Message Content Intent' in the Developer Portal (Bot page).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
