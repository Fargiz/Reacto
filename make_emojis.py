"""Draws Reacto's own emojis: round badges in the icon's indigo to cyan, with white symbols and its smiley.

    python make_emojis.py   ->  emojis/*.png (128x128), emojis/preview.png and emoji_swap.json

Needs Pillow, only on the PC that draws them. The bot itself doesn't use this file."""
import json
import math
import os

from PIL import Image, ImageDraw, ImageFont

PREFIX = 'rc_'
TILE = ((44, 24, 150), (0, 160, 228))             # badge, top to bottom
LINE = (190, 232, 255, 120)                       # thin edge round the badge
SYMBOL = ((255, 255, 255), (232, 246, 255))       # the symbol
DETAIL = ((158, 214, 255), (150, 232, 255))       # its small details
INK = ((34, 18, 128), (0, 84, 176))               # eyes, mouths and cut-outs

S, OUT = 512, 128
HERE = os.path.dirname(os.path.abspath(__file__))
MAIN, ACC, CUT = (255, 0, 0), (0, 255, 0), (0, 0, 255)


def gradient(pair, start=80, end=S - 80):
    img = Image.new('RGBA', (S, S))
    d = ImageDraw.Draw(img)
    for y in range(S):
        t = min(1, max(0, (y - start) / (end - start)))
        d.line([(0, y), (S, y)], fill=tuple(round(a + (b - a) * t) for a, b in zip(*pair)) + (255,))
    return img


def make(draw):
    layer = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    draw(ImageDraw.Draw(layer))
    img, mask = Image.new('RGBA', (S, S), (0, 0, 0, 0)), Image.new('L', (S, S), 0)
    ImageDraw.Draw(mask).ellipse([6, 6, S - 6, S - 6], fill=255)
    img.paste(gradient(TILE, 40, S - 40), (0, 0), mask)
    ImageDraw.Draw(img).ellipse([6, 6, S - 6, S - 6], outline=LINE, width=8)
    *keys, alpha = layer.split()
    none = Image.new('L', (S, S), 0)
    for key, fill in zip(keys, (gradient(SYMBOL), gradient(DETAIL), gradient(INK))):
        img.paste(fill, (0, 0), Image.composite(alpha, none, key.point(lambda v: 255 if v > 127 else 0)))
    return img.resize((OUT, OUT), Image.LANCZOS)


def stroke(d, points, width, fill):
    """A line with round ends and joints."""
    d.line(points, fill=fill, width=width, joint='curve')
    for x, y in points:
        d.ellipse([x - width / 2, y - width / 2, x + width / 2, y + width / 2], fill=fill)


def curve(d, box, a, b, width, fill):
    """Part of an ellipse with round ends."""
    x0, y0, x1, y1 = box
    cx, cy, rx, ry = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2, (y1 - y0) / 2
    stroke(d, [(cx + rx * math.cos(math.radians(t)), cy + ry * math.sin(math.radians(t)))
               for t in range(a, b + 1, 5)], width, fill)


def head(d):
    d.ellipse([92, 92, 420, 420], fill=MAIN)


def eyes(d, y=222):
    for x in (194, 318):
        d.ellipse([x - 27, y - 32, x + 27, y + 32], fill=CUT)


# ── Drawings ──
def react(d):
    d.ellipse([84, 112, 400, 428], fill=MAIN)
    for x in (180, 296):
        d.ellipse([x - 26, 222, x + 26, 284], fill=CUT)
    curve(d, [166, 250, 310, 372], 20, 160, 30, CUT)
    d.ellipse([296, 60, 456, 220], fill=CUT)
    stroke(d, [(376, 96), (376, 184)], 32, MAIN)
    stroke(d, [(332, 140), (420, 140)], 32, MAIN)


def check(d):
    stroke(d, [(140, 270), (222, 350), (376, 176)], 66, MAIN)


def sad(d):
    head(d)
    eyes(d)
    curve(d, [186, 300, 326, 410], 200, 340, 32, CUT)


def sleepy(d):
    d.ellipse([84, 122, 390, 428], fill=MAIN)
    for x in (178, 296):
        curve(d, [x - 38, 226, x + 38, 286], 15, 165, 26, CUT)
    d.ellipse([210, 320, 264, 374], fill=CUT)
    stroke(d, [(336, 84), (420, 84), (336, 174), (420, 174)], 30, ACC)


def ignored(d):
    d.ellipse([184, 104, 328, 248], fill=MAIN)
    d.pieslice([122, 272, 390, 520], 180, 360, fill=MAIN)
    d.rounded_rectangle([122, 372, 390, 400], radius=14, fill=MAIN)
    stroke(d, [(126, 126), (386, 386)], 84, CUT)
    stroke(d, [(126, 126), (386, 386)], 40, ACC)


def warn(d):
    stroke(d, [(256, 126), (398, 366), (114, 366), (256, 126)], 48, MAIN)
    d.polygon([(256, 126), (398, 366), (114, 366)], fill=MAIN)
    stroke(d, [(256, 200), (256, 278)], 38, CUT)
    d.ellipse([234, 318, 278, 362], fill=CUT)


def pause(d):
    for x in (158, 286):
        d.rounded_rectangle([x, 138, x + 68, 374], radius=26, fill=MAIN)


def play(d):
    pts = [(196, 152), (196, 360), (370, 256)]
    stroke(d, pts + pts[:1], 44, MAIN)
    d.polygon(pts, fill=MAIN)


def broom(d):
    stroke(d, [(386, 110), (276, 236)], 36, ACC)
    d.polygon([(226, 194), (322, 278), (244, 410), (104, 292)], fill=MAIN)
    for a, b in (((222, 292), (166, 344)), ((262, 322), (208, 380))):
        stroke(d, [a, b], 18, CUT)
    stroke(d, [(222, 200), (318, 284)], 32, ACC)


def timer(d):
    d.rounded_rectangle([216, 72, 296, 116], radius=16, fill=ACC)
    d.rectangle([238, 100, 274, 150], fill=ACC)
    stroke(d, [(382, 144), (398, 160)], 36, ACC)
    d.ellipse([110, 126, 402, 418], fill=MAIN)
    stroke(d, [(256, 188), (256, 276), (318, 312)], 34, CUT)


def letters(d):
    stroke(d, [(112, 358), (190, 156), (268, 358)], 46, MAIN)
    stroke(d, [(146, 290), (234, 290)], 38, MAIN)
    d.ellipse([288, 242, 408, 378], outline=ACC, width=40)
    stroke(d, [(394, 256), (394, 364)], 38, ACC)


def key(d):
    d.ellipse([96, 164, 280, 348], fill=MAIN)
    d.ellipse([152, 220, 224, 292], fill=CUT)
    d.rounded_rectangle([262, 232, 420, 280], radius=18, fill=MAIN)
    for x, low in ((318, 336), (376, 352)):
        d.rounded_rectangle([x, 250, x + 40, low], radius=12, fill=ACC)


def picture(d):
    d.rounded_rectangle([98, 132, 414, 380], radius=42, fill=MAIN)
    d.ellipse([146, 172, 212, 238], fill=CUT)
    d.polygon([(130, 350), (218, 262), (262, 304), (322, 222), (386, 306), (386, 350)], fill=CUT)


def folder(d):
    d.rounded_rectangle([102, 136, 270, 260], radius=30, fill=ACC)
    d.rounded_rectangle([102, 184, 410, 378], radius=36, fill=MAIN)


def forum(d):
    d.rounded_rectangle([188, 116, 420, 290], radius=54, fill=ACC)
    d.rounded_rectangle([80, 170, 346, 362], radius=68, fill=CUT)
    d.polygon([(144, 330), (144, 424), (236, 340)], fill=MAIN)
    d.rounded_rectangle([96, 186, 330, 348], radius=54, fill=MAIN)
    for x in (158, 213, 268):
        d.ellipse([x - 19, 248, x + 19, 286], fill=CUT)


def save(d):
    d.polygon([(148, 118), (326, 118), (394, 186), (394, 364), (364, 394), (148, 394), (118, 364), (118, 148)],
              fill=MAIN)
    d.rectangle([184, 118, 306, 202], fill=CUT)
    d.rectangle([256, 132, 284, 188], fill=ACC)
    d.rounded_rectangle([172, 258, 340, 394], radius=16, fill=CUT)
    for y in (300, 346):
        stroke(d, [(206, y), (306, y)], 18, ACC)


def restore(d):
    stroke(d, [(256, 118), (256, 276)], 48, MAIN)
    stroke(d, [(182, 212), (256, 286), (330, 212)], 48, MAIN)
    stroke(d, [(124, 296), (124, 376), (388, 376), (388, 296)], 42, ACC)


def dice(d):
    d.rounded_rectangle([118, 118, 394, 394], radius=62, fill=MAIN)
    for x, y in ((188, 188), (324, 188), (256, 256), (188, 324), (324, 324)):
        d.ellipse([x - 29, y - 29, x + 29, y + 29], fill=CUT)


def settings(d):
    for y, knob in ((166, 320), (256, 196), (346, 292)):
        stroke(d, [(122, y), (390, y)], 28, ACC)
        d.ellipse([knob - 42, y - 42, knob + 42, y + 42], fill=MAIN)


def back(d):
    stroke(d, [(294, 154), (192, 256), (294, 358)], 60, MAIN)


def forward(d):
    stroke(d, [(218, 154), (320, 256), (218, 358)], 60, MAIN)


# name: (drawing, the normal emojis in the code that turn into it, what it's for)
EMOJIS = {
    'react': (react, ['⚡'], 'setup'),
    'ok': (check, ['✅'], 'done'),
    'error': (sad, ['❌'], 'error'),
    'warn': (warn, ['⚠️'], 'warning'),
    'empty': (sleepy, ['📭'], 'nothing yet'),
    'ignore': (ignored, ['🔇'], 'ignored'),
    'pause': (pause, ['⏸️'], 'pause'),
    'resume': (play, ['▶️'], 'resume'),
    'random': (dice, ['🎲'], 'random'),
    'cooldown': (timer, ['⏱️'], 'cooldown'),
    'settings': (settings, ['🎛️'], 'settings'),
    'text': (letters, ['🔤'], 'text only'),
    'keyword': (key, ['🔑'], 'keyword'),
    'media': (picture, ['🖼️'], 'attachments'),
    'category': (folder, ['📁'], 'category'),
    'forum': (forum, ['💬'], 'forum'),
    'clear': (broom, ['🧹'], 'clear'),
    'export': (save, ['💾'], 'export'),
    'import': (restore, ['📥'], 'import'),
    'back': (back, ['⬅️'], 'back'),
    'next': (forward, ['➡️'], 'next'),
}


def preview(images, cols=7, w=150, h=138):
    rows = math.ceil(len(images) / cols)
    sheet = Image.new('RGBA', (cols * w, rows * h * 2))
    d = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype('segoeui.ttf', 17)
    except OSError:
        font = ImageFont.load_default()
    for half, (paper, ink) in enumerate((((49, 51, 56), (219, 222, 225)), ((255, 255, 255), (49, 51, 56)))):
        top = half * rows * h
        d.rectangle([0, top, cols * w, top + rows * h], fill=paper)
        for i, (label, img) in enumerate(images):
            x, y = i % cols * w, top + i // cols * h
            sheet.alpha_composite(img.resize((72, 72), Image.LANCZOS), (x + 22, y + 18))
            sheet.alpha_composite(img.resize((20, 20), Image.LANCZOS), (x + 106, y + 44))   # size in a chat line
            d.text((x + w / 2, y + 112), label, font=font, fill=ink, anchor='mm')
    return sheet


if __name__ == '__main__':
    out = os.path.join(HERE, 'emojis')
    os.makedirs(out, exist_ok=True)
    swap, images = {}, []
    for name, (draw, normal, label) in EMOJIS.items():
        img = make(draw)
        img.save(os.path.join(out, PREFIX + name + '.png'), optimize=True)
        swap.update({e: PREFIX + name for e in normal})
        images.append((label, img))
    preview(images).save(os.path.join(out, 'preview.png'))
    with open(os.path.join(HERE, 'emoji_swap.json'), 'w', encoding='utf-8') as fh:
        json.dump(swap, fh, ensure_ascii=False, indent=1)
    print(len(EMOJIS), 'emojis in', out)
