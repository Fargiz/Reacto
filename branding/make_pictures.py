"""Draws the pictures for top.gg and Discord's Discovery. The cards and reactions are the bot's real output,
made by running its own code with made-up names. Needs Pillow and Microsoft Edge.

    python make_pictures.py  ->  ../site/topgg/*.webp and *.jpeg, logo.png, and topgg-background.jpg"""
import asyncio, html, pathlib, re, subprocess, sys, tempfile
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace as N
from unittest.mock import AsyncMock, MagicMock

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent
OUT = ROOT / 'site' / 'topgg'
EDGE = r'C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe'
sys.path.insert(0, str(ROOT))
import discord
import cards
import reacto as r

NAMES = {10: 'memes', 11: 'general', 12: 'Community', 13: 'art-showcase', 14: 'help', 15: 'announcements', 16: 'introductions'}
COLORS = {'Ann': '#c2410c', 'Ben': '#2f6fa8', 'Cleo': '#7a5ba6', 'Dev': '#3c8a66'}


def shoot(page, out, w, h):
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as t:
        src = pathlib.Path(t, 'p.html')
        src.write_text(page, encoding='utf8')
        subprocess.run([EDGE, '--headless', '--disable-gpu', '--hide-scrollbars', f'--user-data-dir={t}/profile',
                        f'--window-size={w},{h}', f'--screenshot={out}', src.as_uri()], check=True, capture_output=True, timeout=60)


def own(name):
    return f'<img class=e src="{(ROOT / "emojis" / (name + ".png")).as_uri()}">'


def markdown(t):
    t = html.escape(t, quote=False)
    t = re.sub(r'&lt;:(\w+):\d+&gt;', lambda m: own(m[1]), t)
    t = re.sub(r'&lt;/([\w ]+):\d+&gt;', r'<a>/\1</a>', t)
    t = re.sub(r'&lt;#(\d+)&gt;', lambda m: f'<a># {NAMES[int(m[1])]}</a>', t)
    t = re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', t)
    t = re.sub(r'`(.+?)`', r'<code>\1</code>', t)
    lines = [f'<h3>{l[3:]}</h3>' if l.startswith('## ') else f'<small>{l[3:]}</small>' if l.startswith('-# ') else l
             for l in t.split('\n')]
    return '<br>'.join(lines).replace('</h3><br>', '</h3>')


def render(view):
    out = []
    for item in view.children[0].children:
        if isinstance(item, discord.ui.Separator):
            out.append('<hr>')
        elif isinstance(item, discord.ui.TextDisplay):
            out.append(f'<p>{markdown(item.content)}</p>')
        elif isinstance(item, discord.ui.ActionRow):
            buttons = [getattr(b, 'item', b) for b in item.children]
            out.append('<p>' + ''.join(f'<u class="{b.style.name}">{own(b.emoji.name)} {html.escape(b.label)}</u>' for b in buttons) + '</p>')
        else:
            raise TypeError(item)
    return '<div class=c>' + ''.join(out) + '</div>'


def channel(id, kind=discord.TextChannel):
    ch = MagicMock(spec=kind)
    ch.id, ch.name, ch.mention = id, NAMES[id], f'<#{id}>'
    ch.permissions_for.return_value = discord.Permissions.all()
    return ch


CHANNELS = {i: channel(i, {12: discord.CategoryChannel, 14: discord.ForumChannel}.get(i, discord.TextChannel)) for i in NAMES}
GUILD = MagicMock(spec=discord.Guild)
GUILD.id = 1
GUILD.get_channel_or_thread = CHANNELS.get


def ask(command, *args, **kwargs):
    """Run a real command and return its card."""
    reply = AsyncMock()
    asyncio.run(command.callback(N(guild=GUILD, guild_id=1, response=N(send_message=reply)), *args, **kwargs))
    return render(reply.await_args.kwargs['view'])


def say(name, text, ch, attachment=''):
    """A message with the reactions the bot's own rules give it."""
    msg = N(content=text, attachments=[1] if attachment else [], embeds=[], message_snapshots=[])
    got = r.reactions_for(msg, r.get_entry(1, ch))
    pic = f'<div class="pic {attachment}"></div>' if attachment else ''
    row = '<div class=r>' + ''.join(f'<i>{e} 1</i>' for e in got) + '</div>' if got else ''
    return (f'<div class=m><span class=a style="background:{COLORS[name]}">{name[0]}</span><div><b>{name}</b>'
            f'<div>{html.escape(text)}</div>{pic}{row}</div></div>')


def scenes(folder):
    r.DATA_DIR, r.CONFIG_FILE = folder, str(pathlib.Path(folder, 'c.json'))
    cards.IDS.update({n: '1' for n in cards.SWAP.values()})
    cards._ORDER[:] = sorted(cards.SWAP, key=len, reverse=True)
    cards.COMMAND_IDS['reacto'] = 1
    mode = lambda v: N(value=v)
    out = {}
    card = ask(r.r_setup, CHANNELS[10], '😂 🔥')
    out['every'] = ('memes', card + say('Ann', 'when the build passes on the first try', 10) + say('Ben', 'my cat has joined the meeting', 10)
                    + say('Cleo', 'me at 3 am: just one more episode', 10))
    ask(r.r_mode, CHANNELS[11], mode('attachments_only'), '😍')
    card = ask(r.r_mode, CHANNELS[11], mode('keyword'), '☀️ 👋', '"good morning" hello')
    out['modes'] = ('general', card + say('Dev', 'Good morning everyone!', 11) + say('Ben', 'sunset from my walk', 11, 'sunset'))
    card = ask(r.r_setup, CHANNELS[16], '👋 🎉 💙 🌟 🥳', pick_random=True)
    r.random.seed(1)
    out['random'] = ('introductions', card + say('Cleo', "Hi, I'm Cleo and I draw comics", 16) + say('Dev', 'Hey all, Dev here. I love chess', 16)
                     + say('Ann', 'Hello! Found you through a friend', 16))
    r.config = {}
    ask(r.r_setup, CHANNELS[12], '👍')
    ask(r.r_setup, CHANNELS[13], '😍 🎨 🔥')
    ask(r.r_mode, CHANNELS[14], mode('keyword'), '✅', 'solved thanks')
    ask(r.r_setup, CHANNELS[15], '🎉 📣')
    ask(r.r_cooldown, CHANNELS[12], 30)
    out['where'] = ('bot-commands', render(r.list_card(GUILD)))
    out['pause'] = ('bot-commands', render(r.change_pause(1, 15, True, CHANNELS[15])) + ask(r.r_cooldown, CHANNELS[13], 60)
                    + render(r.change_pause(1, 15, False, CHANNELS[15])))
    return out


LOOK = """*{box-sizing:border-box}.w{border-radius:26px;background:rgba(15,16,26,.96);border:2px solid rgba(92,200,255,.36);box-shadow:0 20px 70px rgba(0,0,10,.8);display:flex;flex-direction:column;overflow:hidden}
.t{padding:17px 32px;border-bottom:1px solid rgba(255,255,255,.09);font-weight:600;color:#fff;font-size:25px}.t i{color:#5cc8ff;font-style:normal;font-weight:800;margin-right:9px}
.b{flex:1;padding:14px 32px;display:flex;flex-direction:column;justify-content:center;gap:15px}
.m{display:flex;gap:18px}.a{flex:none;width:50px;height:50px;border-radius:50%;display:grid;place-items:center;font-weight:700;color:#fff;margin-top:5px}
.r{display:flex;gap:9px;margin-top:6px}.r i{font-style:normal;font-size:23px;line-height:1.5;padding:1px 12px;border:1px solid rgba(92,140,255,.6);background:rgba(74,80,230,.26);border-radius:10px;color:#cfe0ff}
.c{background:#181a26;border:1px solid #343850;border-radius:14px;padding:12px 24px}.c p{margin:6px 0}h3{margin:0 0 3px;font-size:30px;line-height:1.35;color:#fff}
hr{border:0;border-top:1px solid #373b54;margin:9px 0}.e{height:1.3em;vertical-align:-.28em;margin:0 3px 0 0}b{color:#fff}a{color:#bcd9ff;background:rgba(74,80,230,.36);border-radius:5px;padding:0 6px}
code{background:#282b3d;padding:0 7px;border-radius:5px;font:22px Consolas}small{color:#a0a4ba;font-size:21px}
u{display:inline-block;text-decoration:none;font-weight:600;color:#fff;background:#2b2e42;border-radius:10px;padding:7px 18px;margin-right:10px}u.primary{background:#5865f2}
.pic{width:290px;height:108px;border-radius:12px;margin-top:7px}.sunset{background:radial-gradient(circle at 62% 74%,#fff3c4 0 17px,#ffb65c 19px,transparent 70px),linear-gradient(#3b2a78,#c4527a 48%,#ff9a56 74%,#1d2350 75%,#33306a)}"""
FRAME = '<meta charset=utf8><style>' + LOOK + """body{margin:0;width:1000px;height:840px;overflow:hidden;font:25px/1.42 'Segoe UI','Segoe UI Emoji';color:#dcdde6;
background:radial-gradient(ellipse 75% 55% at 50% 0,rgba(70,60,240,.75),transparent 75%),radial-gradient(ellipse 70% 45% at 60% 100%,rgba(0,150,230,.45),transparent 75%),#080a1c}
.w{position:absolute;inset:40px}.solo .c:only-child{zoom:1.12}</style><div class=w><div class=t><i>#</i>NAME</div><div class="b solo">BODY</div></div>"""
SLIDES = [('1-every', 'every', 'Reactions that add themselves', 'Pick a channel and your emojis. New messages get them.'),
          ('2-modes', 'modes', 'React to what matters', 'Keywords, pictures or text only, each with its own emojis.'),
          ('3-random', 'random', 'A surprise each time', 'One random emoji from your list on each message.'),
          ('4-where', 'where', 'One setup, a whole category', 'Channels, forums and threads, all in one list.'),
          ('5-pause', 'pause', 'Quiet when you want it', 'Pause a channel or the whole server. Your settings stay.')]
SLIDE = """<meta charset=utf8><style>body{margin:0;width:1920px;height:1080px;overflow:hidden;font-family:'Segoe UI';background:radial-gradient(1100px 760px at 76% 45%,rgba(70,60,240,.6),transparent 72%),radial-gradient(900px 560px at 8% 100%,rgba(0,150,230,.4),transparent 70%),#070919}
.l{position:absolute;left:100px;top:0;width:680px;height:1080px;display:flex;flex-direction:column;justify-content:center}.l img{width:120px;margin-bottom:38px}
h1{margin:0 0 26px;font-size:88px;line-height:1.07;font-weight:700;letter-spacing:-.02em;color:#fff}p{margin:0;font-size:40px;line-height:1.36;color:#c5cae0}
.s{position:absolute;left:830px;top:112px;width:1000px;height:856px}.s div{width:920px;height:760px;border-radius:26px;background:url(PIC) -40px -40px;zoom:1.09;box-shadow:0 30px 90px rgba(0,0,10,.9)}
</style><div class=l><img src="LOGO"><h1>TITLE</h1><p>TEXT</p></div><div class=s><div></div></div>"""


def background():
    """Dark indigo, with Reacto's own badges very faint at the sides."""
    spots = [('react', 90, 130, 170, -14), ('ok', 300, 520, 110, 10), ('random', 60, 800, 150, 12), ('media', 330, 910, 90, -8), ('keyword', 360, 70, 90, 9),
             ('forum', 1650, 110, 150, 12), ('react', 1500, 420, 100, -10), ('resume', 1730, 520, 120, -8), ('text', 1560, 800, 130, 10), ('category', 1770, 900, 90, -12)]
    badges = ''.join(f'<img src="{(ROOT / "emojis" / f"rx_{n}.png").as_uri()}" style="left:{x}px;top:{y}px;width:{w}px;transform:rotate({a}deg)">'
                     for n, x, y, w, a in spots)
    return ("<style>body{margin:0;width:1920px;height:1080px;overflow:hidden;background:radial-gradient(1100px 640px at 50% 0,rgba(66,50,210,.5),transparent 72%),"
            "radial-gradient(900px 560px at 85% 100%,rgba(0,140,220,.24),transparent 70%),radial-gradient(800px 500px at 5% 90%,rgba(80,50,220,.24),transparent 70%),#070818}"
            "img{position:absolute;opacity:.1}</style>" + badges)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        made, tmp = scenes(t), pathlib.Path(t)
        def picture(item):
            name, (where, body) = item
            shoot(FRAME.replace('NAME', where).replace('BODY', body), tmp / f'{name}.png', 1000, 840)
            Image.open(tmp / f'{name}.png').convert('RGB').save(OUT / f'{name}.webp', quality=90, method=6)
        def slide(item):
            name, pic, title, text = item
            page = SLIDE
            for key, value in (('PIC', (tmp / f'{pic}.png').as_uri()), ('LOGO', (HERE / 'logo.png').as_uri()), ('TITLE', title), ('TEXT', text)):
                page = page.replace(key, value)
            shoot(page, tmp / f'{name}.png', 1920, 1080)
            Image.open(tmp / f'{name}.png').convert('RGB').save(OUT / f'{name}.jpeg', quality=90, optimize=True)
        with ThreadPoolExecutor(3) as pool:
            list(pool.map(picture, made.items()))
            list(pool.map(slide, SLIDES))
        shoot(background(), tmp / 'bg.png', 1920, 1080)
        Image.open(tmp / 'bg.png').convert('RGB').save(HERE / 'topgg-background.jpg', quality=90, optimize=True)
    Image.open(HERE / 'logo.png').convert('RGBA').resize((256, 256), Image.LANCZOS).save(OUT / 'logo.png', optimize=True)


if __name__ == '__main__':
    main()
