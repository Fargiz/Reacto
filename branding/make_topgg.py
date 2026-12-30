"""Reacto's top.gg page: words, look and the command list. Pictures come from make_pictures.py.

    python make_topgg.py  ->  topgg-description.html, topgg-custom.css, topgg-commands.json, topgg-preview.html (to look at)
                              ../site/topgg/description.txt, custom.css.txt and commands.txt (top.gg's edit pages read these)"""
import html, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

# ── This bot: change all of it ───────────────────────────────────────────────
NAME = 'Reacto'
SITE = 'https://reacto-bot.netlify.app'
ADD = 'https://discord.com/oauth2/authorize?client_id=1092837954466107501'
SUPPORT = 'https://discord.gg/rRzhp3r4vb'
PICS = SITE + '/topgg/'
LOGO = PICS + 'logo.png'
FONT = PICS + 'nunito.woff2'   # Nunito, free under the SIL Open Font License (site/topgg/nunito-license.txt)
ACCENT, ACCENT2, ON_ACCENT = '#5cc8ff', '#4a35d6', '#ffffff'
GLOW = '52,92,230'

LANGS = [('en', 'English', 'ltr')]
PICTURES = ['every.webp', 'modes.webp', 'random.webp', 'where.webp', 'pause.webp', None]
T = {'en': {
    'eyebrow': 'Auto reactions for Discord',
    'title': 'Every message gets the right emoji',
    'lead': 'Pick a channel and your emojis. Reacto adds them to new messages by itself, so memes, art and good news never sit there without a reaction.',
    'add': 'Add to Discord', 'site': 'Website', 'support': 'Support',
    'facts': [  # icon (site/topgg/fact-NAME.svg), title, line below
        ('free', 'Free', 'Every feature is included'),
        ('command', 'One command', '/reacto setup gets you going'),
        ('emoji', 'Your own emojis', "Your server's emojis work too"),
        ('private', 'Private', "Messages aren't saved")],
    'features': [
        ('EVERY MESSAGE', 'Reactions that add themselves.', 'Run /reacto setup once and new messages in that channel get your emojis.',
         ['1 to 3 emojis on each message', "Normal emojis or your server's own", "Skips other bots' messages"]),
        ('ONLY SOME MESSAGES', 'React to what matters.', '/reacto mode adds extra emojis when a message fits.',
         ['Keywords and phrases, up to 25 per channel', 'Pictures, videos and files', 'Messages with text only', 'Use all three in the same channel']),
        ('RANDOM EMOJI', 'A little surprise each time.', 'Give Reacto a list and it picks one for each message.',
         ['Up to 10 emojis in the list', 'Turn on pick_random in /reacto setup', 'Works together with keywords and the other modes']),
        ('CHANNELS, FORUMS, THREADS', 'Set it once for a whole category.', 'Every channel inside follows the category, and threads follow their channel.',
         ['Channels, threads, forums and categories', 'Give one channel its own emojis and they win', '/reacto list shows it all in one place']),
        ('PAUSE AND COOLDOWN', 'Quiet when you want it.', 'Pause one channel or the whole server. Your settings stay.',
         ['Pause and Resume buttons', 'A cooldown for busy channels, up to an hour', 'Skip chosen members and roles']),
        ('FOR SERVER ADMINS', 'Your server, your rules.', 'Everything is under /reacto, for people with Manage Channels.',
         ['Replies only you can see', 'Save your settings to a file and bring them back later', 'Clear a whole channel or just one part of it', 'Never asks for Administrator']),
    ],
    'how': ('HOW IT WORKS', 'Ready in three steps.', [
        ('Add the bot', 'Add Reacto to your server.'),
        ('Pick a channel', 'Run /reacto setup, choose the channel and type your emojis.'),
        ('Send a message', 'The reactions appear on it.')]),
    'faq': ('QUESTIONS', 'Good to know.', [
        ('Is it free?', 'Yes. Every feature is free.'),
        ('Does it save our messages?', 'No. In channels you set up, each message is checked in the moment to decide on a reaction, and is not saved. Reacto keeps your settings: channels, emojis, keywords and who to skip.'),
        ('Which permissions does it need?', 'View Channels, Read Message History, Add Reactions and Use External Emojis.'),
        ("It isn't reacting. What can I check?", "Make sure Reacto can see the channel and add reactions there, then look at /reacto list for a pause or a cooldown. It reacts to new messages only, not old ones. Still stuck? Ask in the support server."),
        ('What happens if I remove it?', "Your server's settings are deleted when Reacto leaves. Use /reacto export first if you want to keep a copy."),
    ]),
    'cta': ('Which emoji fits your server?', 'Pick one and let Reacto do the rest.'),
}}

# ── The page (usually nothing to change below) ───────────────────────────────
CSS = """
.pg{--g:%(ACCENT)s;--t:#ececf0;--t2:#b4b6be;--card:#101119;--card2:#171926;--line:rgba(226,229,234,.12);--btn:linear-gradient(135deg,%(ACCENT2)s,#0a74c4);
 font-family:%(FAMILY)ssystem-ui,-apple-system,'Segoe UI',Roboto,sans-serif;color:var(--t);line-height:1.6;max-width:1000px;margin:0 auto}
.pg *{box-sizing:border-box}
.pg .pick{position:absolute;opacity:0;pointer-events:none}
.pg .langs{display:flex;flex-wrap:wrap;gap:6px;justify-content:center;margin:0 0 22px}
.pg .langs label{cursor:pointer;padding:6px 14px;border-radius:999px;border:1px solid var(--line);background:var(--card);color:var(--t2);font-size:13px;font-weight:600}
.pg .lb{display:none}
.pg .rtl{direction:rtl;text-align:right}
.pg .hero{text-align:center;padding:34px 22px 28px;border:1px solid var(--line);border-radius:22px;background:radial-gradient(ellipse 70%% 60%% at 50%% 0%%,rgba(%(GLOW)s,.16),transparent 70%%),var(--card)}
.pg .hero img{width:64px;height:64px;margin:0 auto 10px;display:block}
.pg .eyebrow{color:var(--g);font-size:12px;font-weight:700;letter-spacing:.14em;text-transform:uppercase;margin:0 0 6px}
.pg .rtl .eyebrow{letter-spacing:0}
.pg h1{font-size:34px;line-height:1.2;margin:0 auto 12px;max-width:700px;color:#fff}
.pg .lead{color:var(--t2);font-size:16.5px;max-width:620px;margin:0 auto 20px}
.pg .btns{display:flex;flex-wrap:wrap;gap:10px;justify-content:center}
.pg .btn{display:inline-block;padding:11px 20px;border-radius:12px;font-weight:700;font-size:15px;text-decoration:none;border:1px solid var(--line);background:var(--card2);color:var(--t)}
.pg .btn.main{background:var(--btn);color:%(ON_ACCENT)s;border-color:transparent}
.pg .facts{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:14px 0 30px}
.pg .fact{display:flex;flex-direction:column;gap:12px;padding:18px;border:1px solid var(--line);border-radius:18px;background:var(--card)}
.pg .fact img{box-sizing:content-box;width:26px;height:26px;padding:11px;margin:0;border-radius:14px;background:var(--btn);flex:none;align-self:flex-start}
.pg .fact strong{display:block;font-size:19px;font-weight:800;line-height:1.25;color:#fff}
.pg .fact span{display:block;color:var(--t2);font-size:15px;line-height:1.4}
.pg .feat{display:grid;grid-template-columns:1fr 1.15fr;gap:26px;align-items:center;padding:26px;margin:0 0 16px;border:1px solid var(--line);border-radius:20px;background:var(--card)}
.pg .feat.flip .words{order:2}
.pg .feat.solo{grid-template-columns:1fr 1fr;border-color:rgba(%(GLOW)s,.35)}
.pg h2{font-size:25px;line-height:1.25;margin:0 0 8px;color:#fff}
.pg .words p{color:var(--t2);margin:0 0 12px}
.pg .words .eyebrow{color:var(--g);margin:0 0 6px}
.pg ul{list-style:none;padding:0;margin:0}
.pg li{position:relative;padding-inline-start:24px;margin:6px 0;color:var(--t);font-size:14.5px}
.pg li::before{content:'';position:absolute;inset-inline-start:2px;top:.55em;width:9px;height:9px;border-radius:3px;background:var(--btn)}
.pg .shot img{width:100%%;height:auto;display:block;border-radius:14px;border:1px solid var(--line)}
.pg .block{padding:26px;margin:0 0 16px;border:1px solid var(--line);border-radius:20px;background:var(--card)}
.pg .steps{display:grid;grid-template-columns:repeat(3,1fr);gap:12px;margin-top:10px}
.pg .step{padding:16px;border-radius:14px;background:var(--card2);border:1px solid var(--line)}
.pg .step b{display:inline-grid;place-items:center;width:30px;height:30px;border-radius:9px;margin-bottom:8px;background:var(--btn);color:%(ON_ACCENT)s}
.pg .step strong{display:block;color:#fff;margin-bottom:2px}
.pg .step span{color:var(--t2);font-size:14px}
.pg details{border:1px solid var(--line);border-radius:12px;background:var(--card2);margin:8px 0;padding:0 16px}
.pg summary{cursor:pointer;padding:13px 0;font-weight:600;color:#fff}
.pg details p{margin:0 0 14px;color:var(--t2)}
.pg .cta{text-align:center;padding:30px 22px;border:1px solid rgba(%(GLOW)s,.4);border-radius:22px;background:radial-gradient(ellipse 70%% 80%% at 50%% 100%%,rgba(%(GLOW)s,.14),transparent 70%%),var(--card)}
.pg .cta h2{margin-bottom:4px}
.pg .cta p{color:var(--t2);margin:0 0 16px}
@media (max-width:760px){.pg h1{font-size:26px}.pg .facts{grid-template-columns:1fr 1fr}.pg .feat,.pg .feat.solo{grid-template-columns:1fr;padding:20px}
.pg .feat.flip .words{order:0}.pg .steps{grid-template-columns:1fr}}
@media (max-width:520px){.pg .facts{grid-template-columns:1fr}.pg .fact{flex-direction:row;align-items:center;gap:15px;padding:15px}.pg .hero{padding-inline:12px}.pg .btns{gap:7px}.pg .btns .btn{padding:11px;font-size:14px}}
"""
CUSTOM_CSS = """/* The long description brings its own design. This only clears top.gg's box around it. */
.entity-content-wrapper {
  background: transparent !important;
  border: 0 !important;
  padding: 0 !important;
  box-shadow: none !important;
}
"""
e = lambda s: html.escape(s, quote=True)

def block(code, direction):
    t = T[code]
    link = lambda url, words, main='': f'<a class="btn{main}" href="{e(url)}">{e(words)}</a>'
    out = [f'<div class="lb pg-{code}{" rtl" if direction == "rtl" else ""}" lang="{code}">',
           f'<section class="hero"><img src="{LOGO}" alt="{e(NAME)}"><p class="eyebrow">{e(t["eyebrow"])}</p><h1>{e(t["title"])}</h1>'
           f'<p class="lead">{e(t["lead"])}</p><div class="btns">{link(ADD, t["add"], " main")}{link(SITE + "/", t["site"])}{link(SUPPORT, t["support"])}</div></section>',
           '<div class="facts">' + ''.join(
               f'<div class="fact"><img src="{PICS}fact-{icon}.svg" alt=""><div><strong>{e(a)}</strong><span>{e(b)}</span></div></div>' for icon, a, b in t['facts']) + '</div>']
    for n, ((eyebrow, title, text, items), pic) in enumerate(zip(t['features'], PICTURES, strict=True)):
        words = f'<p class="eyebrow">{e(eyebrow)}</p><h2>{e(title)}</h2><p>{e(text)}</p>'
        points = '<ul>' + ''.join(f'<li>{e(i)}</li>' for i in items) + '</ul>'
        if pic:
            out.append(f'<section class="feat{" flip" if n % 2 else ""}"><div class="words">{words}{points}</div>'
                       f'<div class="shot"><img src="{PICS}{pic}" alt="{e(title)}" loading="lazy"></div></section>')
        else:
            out.append(f'<section class="feat solo"><div class="words">{words}</div><div>{points}</div></section>')
    eyebrow, title, steps = t['how']
    out.append(f'<section class="block"><p class="eyebrow">{e(eyebrow)}</p><h2>{e(title)}</h2><div class="steps">'
               + ''.join(f'<div class="step"><b>{i}</b><strong>{e(a)}</strong><span>{e(b)}</span></div>' for i, (a, b) in enumerate(steps, 1)) + '</div></section>')
    eyebrow, title, faq = t['faq']
    out.append(f'<section class="block"><p class="eyebrow">{e(eyebrow)}</p><h2>{e(title)}</h2>'
               + ''.join(f'<details><summary>{e(q)}</summary><p>{e(a)}</p></details>' for q, a in faq) + '</section>')
    out.append(f'<section class="cta"><h2>{e(t["cta"][0])}</h2><p>{e(t["cta"][1])}</p><div class="btns">{link(ADD, t["add"], " main")}</div></section></div>')
    return ''.join(out)

def build():
    css = CSS % {**globals(), 'FAMILY': "'Page Font'," if FONT else ''}
    # Doubled class: a little stronger than top.gg's own styles, so ours win
    css = ' '.join(css.split()).replace('.pg ', '.pg.pg ').replace('.pg{', '.pg.pg{')
    if FONT:
        css = f"@font-face{{font-family:'Page Font';font-weight:300 800;font-display:swap;src:url({FONT}) format('woff2')}} " + css
    for code, _, _ in LANGS:   # top.gg allows no scripts, so hidden radio buttons switch the language
        css += f' #pg-{code}:checked~.pg-{code}{{display:block}} #pg-{code}:checked~.langs label[for=pg-{code}]{{background:var(--btn);color:{ON_ACCENT};border-color:transparent}}'
    picks = ''.join(f'<input class="pick" type="radio" name="pgl" id="pg-{c}"{" checked" if i == 0 else ""}>' for i, (c, _, _) in enumerate(LANGS))
    nav = '<nav class="langs">' + ''.join(f'<label for="pg-{c}">{e(n)}</label>' for c, n, _ in LANGS) + '</nav>' if len(LANGS) > 1 else ''
    return f'<style>{css}</style><div class="pg">{picks}{nav}{"".join(block(c, d) for c, _, d in LANGS)}</div>\n'

def commands():
    """The commands in Discord's own format, read from the bot itself."""
    sys.path.insert(0, ROOT)
    import reacto
    def tidy(value):
        if isinstance(value, dict):
            # top.gg refuses the import if these are there
            return {k: tidy(v) for k, v in value.items() if v not in (None, []) and not k.endswith('_localizations')
                    and k not in ('nsfw', 'dm_permission', 'default_member_permissions')}
        return [tidy(v) for v in value] if isinstance(value, list) else value
    return json.dumps([tidy(c.to_dict(reacto.bot.tree)) for c in reacto.bot.tree.get_commands()], ensure_ascii=False, indent=1)

def save(name, text):
    with open(os.path.join(HERE, name), 'w', encoding='utf-8', newline='\n') as fh:
        fh.write(text)

if __name__ == '__main__':
    page = build()
    assert '\u2014' not in page, 'there is an em dash in the text'
    save('topgg-description.html', page)
    save('../site/topgg/description.txt', page)
    save('topgg-custom.css', CUSTOM_CSS)
    save('../site/topgg/custom.css.txt', CUSTOM_CSS)
    save('topgg-commands.json', commands())
    save('../site/topgg/commands.txt', commands())
    save('topgg-preview.html', '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
         '<style>body{margin:0;padding:20px 16px;background:#07081a url(topgg-background.jpg) center/cover fixed}</style>' + page.replace(PICS, '../site/topgg/'))
    print(f'{len(page):,} characters in topgg-description.html')
