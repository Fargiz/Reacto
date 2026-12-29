"""My bots' card look, for discord.py 2.6 or newer. Copy this file into the bot's folder. It reads the
bot's own emoji_swap.json (made by make_emojis.py) and emoji_ids.json (made by upload_emojis.py). See DESIGN.md.

    from cards import card, small
    await interaction.response.send_message(view=card("📊 This week", "You sent **120** messages.",
        fields=[("Best day", "Friday"), ("Streak", "6 days")], footer="Counted since Monday", rows=[[button]]))

Write normal emojis in the code: they turn into the bot's own when the card is made. Reacto also shows emojis
and words that people typed: wrap those in raw() so they stay exactly as they were."""
import json, os, re
import discord

HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT = 4000   # Discord's cap on all the text in one message

def _load(name):
    try:
        with open(os.path.join(HERE, name), encoding='utf-8') as fh:
            return json.load(fh)
    except FileNotFoundError:
        return {}

IDS, SWAP = _load('emoji_ids.json'), _load('emoji_swap.json')
_ORDER = sorted((e for e in SWAP if SWAP[e] in IDS), key=len, reverse=True)

COMMAND_IDS = {}   # command name -> ID, filled in once Discord has the commands

def _clickable(match) -> str:
    """`/reacto setup` as a link that puts the command in the message box. Plain text until the ID is known."""
    name = match[1]
    return f"</{name}:{COMMAND_IDS[name.split()[0]]}>" if name.split()[0] in COMMAND_IDS else match[0]

def raw(text: str) -> str:
    """Text from people, hidden from brand() until the bot's own emojis are in place."""
    return "\ue000" + text.encode().hex() + "\ue001"

def brand(text: str) -> str:
    """The bot's emojis in place of the standard ones. Until they're uploaded, the text stays as it is."""
    for std in _ORDER:
        text = text.replace(std, f"<:{SWAP[std]}:{IDS[SWAP[std]]}>")
    text = re.sub(r"`/([a-z]+(?: [a-z]+)*)`", _clickable, text)
    return re.sub("\ue000([0-9a-f]*)\ue001", lambda m: bytes.fromhex(m[1]).decode(), text)

def emoji(std: str):
    """The bot's emoji for a button or menu option, or the standard one if it has none."""
    name = SWAP.get(std)
    return discord.PartialEmoji(name=name, id=int(IDS[name])) if name in IDS else std

def bar(done: int, total: int, width: int = 12) -> str:
    filled = round(width * min(done, total) / total) if total else 0
    return "▰" * filled + "▱" * (width - filled)

def _brand_item(item):
    inner = getattr(item, 'item', item)   # a DynamicItem holds its button inside
    for part in (inner.options if isinstance(inner, discord.ui.Select) else [inner]):
        if getattr(part, 'emoji', None) and not part.emoji.id:
            part.emoji = emoji(str(part.emoji))
    return item

def card(title: str = '', text: str = '', *, fields=(), sections=(), footer: str = '', image: str = '',
         thumbnail: str = '', file: str = '', rows=(), timeout=None) -> discord.ui.LayoutView:
    """fields: (name, value) pairs, one line each. sections: (heading, text) pairs, each with a line above it.
    rows: lists of up to 5 buttons, or one dropdown. image / thumbnail: a link or 'attachment://name.png'.
    file: the name of a file sent with the message."""
    head = "\n".join(p for p in (f"## {title}" if title else '', text.strip()) if p)
    blocks = [(head, False)] if head else []
    if fields:
        blocks.append(("\n".join(f"**{n}** · {v}" for n, v in fields), False))
    blocks += [(f"**{h}**\n{t}" if h else t, True) for h, t in sections]
    blocks = [(brand(b), line) for b, line in blocks]
    foot = brand(f"-# {footer}") if footer else ''
    over = sum(len(b) for b, _ in blocks) + len(foot) - LIMIT
    if over > 0:   # shorten the longest part, ending on a whole line so no emoji or link is cut
        i = max(range(len(blocks)), key=lambda n: len(blocks[n][0]))
        body, line = blocks[i]
        cut = body[:max(1, len(body) - over - 2)]
        blocks[i] = ((cut.rsplit("\n", 1)[0] if "\n" in cut else cut) + "\n…", line)
    box = discord.ui.Container()   # no colour bar, ever
    for i, (block, line) in enumerate(blocks):
        if line and i:
            box.add_item(discord.ui.Separator())
        words = discord.ui.TextDisplay(block)
        box.add_item(discord.ui.Section(words, accessory=discord.ui.Thumbnail(thumbnail)) if thumbnail and i == 0 else words)
    if image:
        box.add_item(discord.ui.MediaGallery(discord.MediaGalleryItem(image)))
    if file:
        box.add_item(discord.ui.File(f"attachment://{file}"))
    if foot:
        box.add_item(discord.ui.TextDisplay(foot))
    if rows:
        box.add_item(discord.ui.Separator())
        for items in rows:
            row = discord.ui.ActionRow()
            for item in items:
                row.add_item(_brand_item(item))
            box.add_item(row)
    layout = discord.ui.LayoutView(timeout=timeout)
    layout.add_item(box)
    return layout

def small(text: str) -> discord.ui.LayoutView:
    """A short reply ("Saved.", an error) in the same box."""
    return card(text=text)
