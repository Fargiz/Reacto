"""Run with: python -m pytest test_reacto.py"""
import asyncio
import inspect
import itertools
import json
import os
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, MagicMock

import aiohttp
import discord
import pytest

import cards
import reacto as r


@pytest.fixture(autouse=True)
def fresh(tmp_path, monkeypatch):
    monkeypatch.setattr(r, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(r, "CONFIG_FILE", str(tmp_path / "reacto_config.json"))
    monkeypatch.setattr(r, "config", {})
    monkeypatch.setattr(r, "REACTION_STAGGER", 0)
    return tmp_path


MESSAGE_IDS = itertools.count(1)


def fake_channel(id, category_id=None, perms=discord.Permissions.all()):
    return NS(id=id, category_id=category_id, permissions_for=lambda me: perms)


def message(content="", attachments=(), embeds=(), snapshots=(), bot=False):
    return NS(id=next(MESSAGE_IDS), content=content, attachments=list(attachments), embeds=list(embeds),
              message_snapshots=list(snapshots), author=NS(bot=bot, id=7), guild=NS(id=1, me=object()),
              channel=fake_channel(2), type=discord.MessageType.default,
              created_at=discord.utils.utcnow(), add_reaction=AsyncMock())


def entry(**kw):
    return r.clean_entry(kw)


def reacted(msg):
    return [c.args[0] for c in msg.add_reaction.await_args_list]


def http_error(cls, status, code):
    return cls(NS(status=status, reason="x"), {"code": code, "message": "x"})


# ── parsing ──
@pytest.mark.parametrize("text,expected", [
    ("👍 🔥", ["👍", "🔥"]),
    ("👍🔥", ["👍", "🔥"]),                       # no space
    ("❤", ["❤️"]), ("❤️", ["❤️"]),               # normalised
    ("1️⃣ ⏰ ‼️ ™️", ["1️⃣", "⏰", "‼️", "™️"]),      # rejected by the old regex
    ("🏴󠁧󠁢󠁥󠁮󠁧󠁿 🇧🇩 👨‍👩‍👧 👍🏽", ["🏴󠁧󠁢󠁥󠁮󠁧󠁿", "🇧🇩", "👨‍👩‍👧", "👍🏽"]),
    ("<:a_b:123><a:x:45>👍", ["<:a_b:123>", "<a:x:45>", "👍"]),
    ("👍 👍", ["👍"]),
])
def test_emojis_valid(text, expected):
    assert r.parse_emojis(text) == (expected, [])


@pytest.mark.parametrize("text", ["漢", "hello", ":fire:", "5"])
def test_emojis_invalid(text):
    assert r.parse_emojis(text) == ([], [text])


def test_keywords():
    assert r.parse_keywords('hype, "Good  morning" don\'t') == ["hype", "good morning", "don't"]
    assert r.parse_keywords("“good night” clip") == ["good night", "clip"]
    assert r.parse_keywords('""') == []


@pytest.mark.parametrize("text,kw,hit", [
    ("Total HYPE!", "hype", True), ("hyped", "hype", False), ("i love C++!", "c++", True),
    ("wow🔥", "🔥", False), ("wow 🔥", "🔥", True), ("I don’t know", "don't", True),
])
def test_keyword_hit(text, kw, hit):
    assert r.keyword_hit(text, [kw]) is hit


# ── config ──
def test_old_formats_are_upgraded_once(fresh):
    path = fresh / "reacto_config.json"
    path.write_text(json.dumps({"1": {
        "2": ["👍"], "3": None, "4": {"emojis": ["🔥"], "mode": "bogus"},
        "5": {"emojis": [], "mode": "text_only", "mode_emojis": ["😆"], "keywords": []}}, "9": 5}), "utf-8")
    cfg = r.load_config()
    channels = cfg["1"]["channels"]
    assert set(channels) == {"2", "4", "5"}
    assert channels["2"]["emojis"] == ["👍"] and channels["4"]["modes"] == {}
    assert channels["5"]["modes"] == {"text_only": ["😆"]}
    assert len(list(fresh.glob("*.bak"))) == 1
    for bak in fresh.glob("*.bak"):
        bak.unlink()
    assert r.load_config() == cfg and not list(fresh.glob("*.bak"))


@pytest.mark.parametrize("text", ["{oops", "[]"])
def test_load_corrupt(fresh, text):
    (fresh / "reacto_config.json").write_text(text)
    assert r.load_config() == {} and list(fresh.glob("*.bak"))


@pytest.mark.parametrize("raw", [5, [], {"channels": 5}, {"channels": {"x": {}, "²": {}, "9" * 5000: {}}},
                                 {"ignored_users": 3, "ignored_roles": [1, None, "a"]}])
def test_clean_guild_survives_junk(raw):
    guild, _ = r.clean_guild(raw)
    assert guild == r.clean_guild({})[0]


def test_unreadable_config_is_not_treated_as_empty(fresh):
    (fresh / "reacto_config.json").mkdir()
    with pytest.raises(OSError):
        r.load_config()


def test_set_entry_roundtrip_and_failed_save(fresh, monkeypatch):
    r.set_entry(1, 2, entry(emojis=["👍"]))
    assert r.load_config() == r.config
    with monkeypatch.context() as m:
        m.setattr(r.os, "replace", MagicMock(side_effect=OSError("disk full")))
        with pytest.raises(OSError):
            r.set_entry(1, 2, None)
    assert r.get_entry(1, 2) and not list(fresh.glob("*.tmp"))


# ── reacting ──
IMG = NS(image=NS(url="x"), thumbnail=None, video=None)


@pytest.mark.parametrize("mode,msg,hit", [
    ("text_only", message("hi"), True), ("text_only", message("hi", ["f"]), False),
    ("text_only", message("http://x", embeds=[IMG]), True), ("text_only", message(), False),
    ("keyword", message("so hype"), True), ("keyword", message("meh"), False),
    ("attachments_only", message("", ["f"]), True), ("attachments_only", message("hi"), False),
    ("attachments_only", message("", snapshots=[NS(attachments=["f"], embeds=[])]), True),
])
def test_modes(mode, msg, hit):
    e = entry(emojis=["👍"], modes={mode: ["👍", "🎯"]}, keywords=["hype"])
    assert r.reactions_for(msg, e) == (["👍", "🎯"] if hit else ["👍"])


def test_several_modes_and_random():
    e = entry(modes={"text_only": ["🔤"], "keyword": ["🎯"], "attachments_only": ["📷"]}, keywords=["hype"])
    assert set(r.reactions_for(message("hype"), e)) == {"🔤", "🎯"}
    assert set(r.reactions_for(message("hype", ["f"]), e)) == {"🎯", "📷"}
    e = entry(emojis=["👍", "🔥", "😂"], random=True)
    picks = [r.reactions_for(message("a"), e) for _ in range(200)]
    assert all(len(p) == 1 for p in picks) and {p[0] for p in picks} == {"👍", "🔥", "😂"}


def send(*msgs):
    async def run():
        for m in msgs:
            await r.bot.on_message(m)
    asyncio.run(run())
    return [reacted(m) for m in msgs]


def in_channel(channel, content="a"):
    msg = message(content)
    msg.channel = channel
    return msg


def fake_thread(id, parent):
    thread = MagicMock(spec=discord.Thread, id=id, parent_id=parent.id)
    thread.parent = parent
    thread.permissions_for.return_value = discord.Permissions.all()
    return thread


def test_ignores_bots_and_unconfigured():
    r.set_entry(1, 2, entry(emojis=["👍"]))
    assert send(message("a"), message("a", bot=True), in_channel(fake_channel(99))) == [["👍"], [], []]


def test_inheritance():
    channel, other = fake_channel(20, 50), fake_channel(21, 50)
    thread = fake_thread(200, channel)
    r.set_entry(1, 50, entry(emojis=["📁"]))
    assert send(in_channel(channel), in_channel(other), in_channel(thread)) == [["📁"]] * 3
    r.set_entry(1, 20, entry(emojis=["👍"]))
    assert send(in_channel(channel), in_channel(other), in_channel(thread)) == [["👍"], ["📁"], ["👍"]]
    r.set_entry(1, 200, entry(paused=True))              # exclude one thread
    assert send(in_channel(channel), in_channel(thread)) == [["👍"], []]


def test_server_pause_and_ignores():
    r.set_entry(1, 2, entry(emojis=["👍"]))
    user, role = message("a"), message("a")
    user.author.id = 70
    role.author.roles = [NS(id=80)]
    with r.editing(1) as s:
        s["ignored_users"].append("70")
        s["ignored_roles"].append("80")
    assert send(user, role, message("a")) == [[], [], ["👍"]]
    with r.editing(1) as s:
        s["paused"] = True
    assert send(message("a")) == [[]]


def test_no_requests_without_permission():
    r.set_entry(1, 2, entry(emojis=["👍"]))
    assert send(in_channel(fake_channel(2, perms=discord.Permissions.none()))) == [[]]


def test_cooldown(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(r.time, "monotonic", lambda: now[0])
    r.bot.last_reacted.clear()
    r.set_entry(1, 2, entry(emojis=["👍"], modes={"attachments_only": ["📷"]}, cooldown=10))
    first, second, third = message("http://x"), message("b"), message("c")
    assert send(first, second) == [["👍"], []]
    for m in (first, second):
        m.embeds = [IMG]
        asyncio.run(r.bot.on_raw_message_edit(NS(message=m)))
    assert reacted(first) == ["👍", "📷"] and reacted(second) == []
    now[0] += 10
    assert send(third) == [["👍"]]


def test_late_link_preview():
    r.set_entry(1, 2, entry(emojis=["👍"], modes={"attachments_only": ["🎯"]}))
    msg, old = message("http://x", embeds=[IMG]), message("http://x", embeds=[IMG])
    old.created_at -= r.LATE_EMBED_WINDOW * 2
    for m in (msg, old):
        asyncio.run(r.bot.on_raw_message_edit(NS(message=m)))
    assert reacted(msg) == ["🎯"] and reacted(old) == []


@pytest.mark.parametrize("error,calls", [
    (http_error(discord.Forbidden, 403, 50013), 1),
    (http_error(discord.NotFound, 404, 10008), 1),
    (http_error(discord.NotFound, 404, 10014), 2),
])
def test_reaction_errors(error, calls):
    msg = message()
    msg.add_reaction.side_effect = error
    asyncio.run(r.bot.react(msg, ["👍", "🔥"]))
    assert msg.add_reaction.await_count == calls


# ── commands ──
def ctx(**denied):
    perms = discord.Permissions.all()
    perms.update(**{k: False for k in denied})
    channel = MagicMock(id=2, mention="<#2>", category_id=None)
    channel.permissions_for.return_value = perms
    guild = MagicMock(id=1)
    inter = NS(guild_id=1, guild=guild, followup=NS(send=AsyncMock()),
               response=NS(send_message=AsyncMock(), defer=AsyncMock(), is_done=lambda: False))
    return inter, channel


def call(cmd, inter, *args, **kw):
    asyncio.run(cmd.callback(inter, *args, **kw))
    for send in (inter.response.send_message, inter.followup.send):
        for sent in send.await_args_list:                 # every reply is a private card
            assert not sent.args and sent.kwargs["ephemeral"]
            assert isinstance(sent.kwargs["view"], discord.ui.LayoutView)


def reply(inter):
    return inter.response.send_message.await_args


def words(view):
    """All the text on a card."""
    return "\n".join(i.content for i in view.walk_children() if isinstance(i, discord.ui.TextDisplay))


def said(inter):
    return words(reply(inter).kwargs["view"])


def buttons(view):
    return {b.label: b for b in view.walk_children() if isinstance(b, (discord.ui.Button, r.CardButton))
            for b in [getattr(b, "item", b)]}


KW, TEXT = NS(value="keyword"), NS(value="text_only")


def test_command_flow():
    inter, ch = ctx()
    call(r.r_setup, inter, ch, "👍🔥")
    call(r.r_mode, inter, ch, KW, "🎯", 'hype "good morning"')
    call(r.r_mode, inter, ch, KW, None, "clip")          # keeps this mode's emojis
    call(r.r_mode, inter, ch, TEXT, "🔤")                # adds a second mode
    call(r.r_cooldown, inter, ch, 30)
    assert r.get_entry(1, 2) == {"emojis": ["👍", "🔥"], "random": False, "cooldown": 30, "paused": False,
                                 "modes": {"keyword": ["🎯"], "text_only": ["🔤"]}, "keywords": ["clip"]}
    call(r.r_list, inter)
    text = said(inter)
    assert all(x in text for x in ("clip", "🔤", "30 seconds"))
    call(r.r_clear, inter, ch, KW)
    assert list(r.get_entry(1, 2)["modes"]) == ["text_only"] and r.get_entry(1, 2)["keywords"] == []
    call(r.r_clear, inter, ch, NS(value="basic"))
    call(r.r_clear, inter, ch, NS(value="modes"))        # nothing left to do: entry goes away
    assert r.config == {}


def test_random_pool_limit():
    inter, ch = ctx()
    ten = "👍🔥😂🎯😀😁😅😊😎🥳"
    with pytest.raises(r.UserError):
        call(r.r_setup, inter, ch, ten)
    call(r.r_setup, inter, ch, ten, True)
    assert len(r.get_entry(1, 2)["emojis"]) == 10 and r.get_entry(1, 2)["random"]
    with pytest.raises(r.UserError):
        call(r.r_setup, inter, ch, ten + "🤖", True)


def test_pause_and_resume():
    inter, ch = ctx()
    call(r.r_pause, inter, ch)                            # excludes a channel with no settings
    assert r.get_entry(1, 2)["paused"]
    call(r.r_setup, inter, ch, "👍")
    assert "still paused" in said(inter)
    call(r.r_pause, inter)
    call(r.r_resume, inter, ch)
    assert "whole server still is" in said(inter)
    call(r.r_resume, inter)
    assert not r.config["1"]["paused"] and not r.get_entry(1, 2)["paused"]
    with pytest.raises(r.UserError):
        call(r.r_resume, inter)
    call(r.r_clear, inter, ch)
    ch.category_id = 50
    r.set_entry(1, 50, entry(emojis=["👍"], paused=True))
    with pytest.raises(r.UserError, match="through its category"):
        call(r.r_resume, inter, ch)


def test_ignore_toggles():
    inter, _ = ctx()
    user = MagicMock(spec=discord.Member, id=70, mention="<@70>")
    role = MagicMock(spec=discord.Role, id=80, mention="<@&80>")
    role.is_default.return_value = False
    call(r.r_ignore, inter, user)
    call(r.r_ignore, inter, role)
    assert r.config["1"]["ignored_users"] == ["70"] and r.config["1"]["ignored_roles"] == ["80"]
    call(r.r_list, inter)
    assert "<@&80> <@70>" in said(inter)
    call(r.r_ignore, inter, user)
    call(r.r_ignore, inter, role)
    assert r.config == {}
    role.is_default.return_value = True
    with pytest.raises(r.UserError):
        call(r.r_ignore, inter, role)


def test_export_import_roundtrip():
    inter, ch = ctx()
    with pytest.raises(r.UserError):
        call(r.r_export, inter)
    call(r.r_setup, inter, ch, "👍🔥")
    call(r.r_mode, inter, ch, KW, "🎯", "hype")
    before = r.config
    call(r.r_export, inter)
    data = reply(inter).kwargs["file"].fp.read()
    call(r.r_clear, inter, ch)
    call(r.r_import, inter, NS(size=len(data), read=AsyncMock(return_value=data)))
    assert r.config == before
    inter.guild.get_channel_or_thread.return_value = None  # another server: channels don't exist
    assert r.read_import(data, inter.guild)[1] == 1


@pytest.mark.parametrize("data", [
    b"nope", b"[]", b"{}", b"\xff\xfe", b"[" * 100000,
    json.dumps({"channels": {"2": {"emojis": ["abc"]}}}).encode(),
    json.dumps({"channels": {"2": {"emojis": ["👍", "🔥", "😂", "🎯"]}}}).encode(),
    json.dumps({"channels": {"2": {"emojis": ["<:gone:1>"]}}}).encode(),
    json.dumps({"channels": {"2": {"emojis": ["👍"], "keywords": ["x" * 51]}}}).encode(),
    json.dumps({"channels": {}, "ignored_users": [str(i) for i in range(26)]}).encode(),
])
def test_bad_imports_change_nothing(data):
    inter, ch = ctx()
    call(r.r_setup, inter, ch, "👍")
    before = r.config
    with pytest.raises(r.UserError):
        call(r.r_import, inter, NS(size=len(data), read=AsyncMock(return_value=data)))
    assert r.config == before


def test_command_rejections():
    inter, ch = ctx()
    for cmd, args in [
        (r.r_setup, ("👍🔥😂🎯",)), (r.r_setup, ("abc",)), (r.r_setup, ("<:gone:123>",)),
        (r.r_mode, (KW, None, "hype")), (r.r_mode, (KW, "🎯", None)), (r.r_mode, (KW, "🎯", '""')),
        (r.r_mode, (TEXT, "🎯", "hype")), (r.r_cooldown, (5,)),
        (r.r_mode, (KW, "🎯", " ".join(map(str, range(26))))), (r.r_clear, ()),
    ]:
        with pytest.raises(r.UserError):
            call(cmd, inter, ch, *args)
    assert r.config == {}


def test_permissions():
    inter, ch = ctx(read_message_history=1)
    with pytest.raises(r.UserError, match="Read Message History"):
        call(r.r_setup, inter, ch, "👍")
    inter, ch = ctx(use_external_emojis=1)
    call(r.r_setup, inter, ch, "👍")                      # not needed for standard emojis


def test_list_fits_on_cards():
    big = entry(emojis=["<:some_long_emoji_name:123456789012345678>"] * 10, random=True, paused=True, cooldown=9,
                modes={m: ["<:some_long_emoji_name:123456789012345678>"] * 2 for m in r.MODES},
                keywords=["x" * 48 + str(j) for j in range(10, 35)])
    with r.editing(1) as s:
        s["ignored_users"] = s["ignored_roles"] = [str(10 ** 18 + i) for i in range(25)]
        s["channels"] = {str(i): big if i % 3 else entry(emojis=["👍"]) for i in range(60)}
    guild = MagicMock(id=1)
    seen = 0
    for page in range(len(r.list_pages(guild))):
        view = r.list_card(guild, page)
        assert view.content_length() <= 4000 and view.total_children_count <= 40
        assert "…" not in words(view)
        seen += words(view).count("**<#")
    assert seen == 60


def test_people_s_emojis_stay_theirs(monkeypatch):
    """Someone's own check mark must not turn into the bot's."""
    monkeypatch.setattr(cards, "IDS", dict.fromkeys(cards.SWAP.values(), "1234567890123456789"))
    monkeypatch.setattr(cards, "_ORDER", list(cards.SWAP))
    inter, ch = ctx()
    call(r.r_setup, inter, ch, "✅")
    call(r.r_mode, inter, ch, KW, "⚡", "💾")
    for text in (said(inter), words(r.list_card(inter.guild))):
        assert "⚡" in text and "`💾`" in text and "\ue000" not in text
        assert "<:rx_keyword:" in text and "<:rx_export:" not in text
    assert "✅" in text


def test_commands_are_clickable(monkeypatch):
    inter, ch = ctx()
    assert "`/reacto setup`" in words(r.list_card(inter.guild))       # before Discord gave us the ID
    monkeypatch.setitem(cards.COMMAND_IDS, "reacto", 123)
    assert "</reacto setup:123>" in words(r.list_card(inter.guild))
    call(r.r_setup, inter, ch, "👍")
    assert "</reacto mode:123>" in said(inter)
    call(r.r_mode, inter, ch, KW, "🎯", '"/reacto setup"')            # someone's keyword stays as typed
    assert "`/reacto setup`" in said(inter)


def test_every_code_emoji_is_drawn():
    with open(r.__file__, encoding="utf-8") as fh:
        source = fh.read().split("# ── Command helpers")[1]
    source = "\n".join(x for x in source.splitlines()
                       if not any(w in x for w in ("describe(", "Choice(", "Group(", "emojis=\"1-3", "description=")))
    used = {m["emoji"] for m in r.emoji_lib.emoji_list(source)}
    assert used <= set(cards.SWAP), used - set(cards.SWAP)
    drawn = {f[:-4] for f in os.listdir(os.path.join(cards.HERE, "emojis"))} - {"preview"}
    assert set(cards.SWAP.values()) == drawn


def press(guild, button):
    match = r.CardButton.__discord_ui_compiled_template__.fullmatch(button.custom_id)
    return asyncio.run(r.CardButton.from_custom_id(None, button, match)).press(guild)


def test_buttons():
    with r.editing(1) as s:
        s["channels"] = {str(i): entry(emojis=["👍"]) for i in range(20)}
    guild = MagicMock(id=1)
    first = r.list_card(guild)
    assert buttons(first)["Back"].disabled and "Page 1 of 3" in words(first)
    second = press(guild, buttons(first)["Next"])
    assert "Page 2 of 3" in words(second)
    paused = press(guild, buttons(second)["Pause server"])
    assert r.config["1"]["paused"] and "Page 2 of 3" in words(paused)
    press(guild, buttons(paused)["Resume server"])
    assert not r.config["1"]["paused"]
    for channel_id in (0, 5):
        off = r.change_pause(1, channel_id, True)
        on = press(guild, buttons(off)["Resume"])
        assert "reacting again" in words(on) and "Pause" in buttons(on)
    r.config = {}
    assert "Nothing set up yet" in words(press(guild, buttons(first)["Next"]))


def test_button_errors_reply_privately():
    inter, _ = ctx()
    asyncio.run(r.CardButton("resume", 0).callback(inter))
    assert "not paused" in said(inter) and reply(inter).kwargs["ephemeral"]


def test_no_card_has_a_colour():
    inter, ch = ctx()
    call(r.r_setup, inter, ch, "👍")
    box = reply(inter).kwargs["view"].children[0]
    assert isinstance(box, discord.ui.Container) and box.accent_colour is None


def test_error_handler_always_replies():
    for err in (r.UserError("x"), discord.app_commands.AppCommandError("y")):
        inter, _ = ctx()
        asyncio.run(r.on_command_error(inter, err))
        inter.response.send_message.assert_awaited_once()


def test_command_payload_within_discord_limits():
    payload = r.reacto.to_dict(r.bot.tree)
    assert {o["name"] for o in payload["options"]} == {
        "setup", "mode", "clear", "list", "cooldown", "ignore", "pause", "resume", "export", "import"}
    for sub in payload["options"]:
        for item in (sub, *sub["options"]):
            assert 1 <= len(item["description"]) <= 100
            assert all(len(c["name"]) <= 100 for c in item.get("choices", []))


def test_annotations_exist_at_runtime():
    """Python 3.13 (the VPS) evaluates annotations on import, 3.14 only when asked."""
    for obj in (*vars(r).values(), *vars(r.Reacto).values()):
        if inspect.isfunction(obj):
            inspect.get_annotations(obj)


# ── server count on top.gg ──
def count_bot(monkeypatch, outcomes):
    monkeypatch.setenv("TOPGG_TOKEN", "abc")
    send = AsyncMock(side_effect=outcomes)
    monkeypatch.setattr(r, "send_count", send)
    me = NS(guilds=[1, 2, 3], is_ready=lambda: True, user=NS(id=9), sent_count=None)
    return me, send


def test_count_is_sent_once_until_it_changes(monkeypatch):
    me, send = count_bot(monkeypatch, [[204, 200], [204, 200]])

    async def run():
        await r.Reacto.share_count.coro(me)
        await r.Reacto.share_count.coro(me)
        assert send.await_count == 1 and send.await_args.args[1:] == ("abc", 9, 3)
        me.guilds.append(4)
        await r.Reacto.share_count.coro(me)
        assert send.await_count == 2 and me.sent_count == 4
    asyncio.run(run())


def test_count_is_retried_after_a_failure(monkeypatch):
    me, send = count_bot(monkeypatch, [aiohttp.ClientError(), [204, 401], [204, 200]])

    async def run():
        for expected in (None, None, 3):
            await r.Reacto.share_count.coro(me)
            assert me.sent_count == expected
    asyncio.run(run())


# ── joined or left a server ──
def owner_bot(team=None):
    owner = NS(send=AsyncMock())
    me = NS(application=NS(team=team, owner=NS(id=5)), guilds=[1, 2], fetch_user=AsyncMock(return_value=owner))
    me.tell_owner = lambda guild, joined: r.Reacto.tell_owner(me, guild, joined)
    return me, owner


def sent_text(owner):
    view = owner.send.await_args.kwargs["view"]
    return "\n".join(i.content for i in view.walk_children() if isinstance(i, discord.ui.TextDisplay))


def test_owner_hears_about_joins_and_leaves():
    async def run():
        me, owner = owner_bot()
        guild = NS(id=77, name="[x](http://e.vil) **A** 📭 `/reacto setup`", member_count=1234)
        await r.Reacto.on_guild_join(me, guild)
        text = sent_text(owner)
        me.fetch_user.assert_awaited_with(5)
        assert "Joined a server" in text and "1,234" in text and "**Servers now** · 2" in text
        assert r"\[x\]\(http://e.vil\) \*\*A\*\* 📭" in text  # shown as typed: no link, no bold, no swapped emoji
        r.config["77"] = r.clean_guild({"channels": {"5": {"emojis": ["👍"]}}})[0]
        await r.Reacto.on_guild_remove(me, guild)
        assert "Left a server" in sent_text(owner) and "77" not in r.config
    asyncio.run(run())


def test_owner_message_can_fail_and_teams_work():
    async def run():
        me, owner = owner_bot(team=NS(owner_id=8))
        owner.send.side_effect = http_error(discord.Forbidden, 403, 50007)
        await r.Reacto.on_guild_join(me, NS(id=7, name="A", member_count=None))
        me.fetch_user.assert_awaited_with(8)
    asyncio.run(run())
