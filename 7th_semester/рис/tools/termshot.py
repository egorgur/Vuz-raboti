"""Рисует вывод команды в виде окна терминала: termshot.py out.png "команда" < вывод.txt"""
import sys
import textwrap

from PIL import Image, ImageDraw, ImageFont

FONT = "/usr/share/fonts/google-noto-vf/NotoSansMono[wght].ttf"
SIZE, PAD, MAXW = 26, 24, 100
BG, FG, PROMPT, BAR = (30, 32, 36), (220, 222, 225), (120, 200, 120), (55, 58, 64)

out, cmd = sys.argv[1], sys.argv[2]
text = sys.stdin.read().rstrip("\n").expandtabs(4)
lines = [("$ " + cmd, PROMPT)]
for ln in text.split("\n"):
    for part in textwrap.wrap(ln, MAXW, replace_whitespace=False, drop_whitespace=False) or [""]:
        lines.append((part, FG))

font = ImageFont.truetype(FONT, SIZE)
font.set_variation_by_name("Regular") if hasattr(font, "set_variation_by_name") else None
cw = font.getlength("M")
lh = int(SIZE * 1.35)
w = int(max(len(t) for t, _ in lines) * cw) + 2 * PAD
w = max(w, 600)
bar = 40
h = bar + PAD * 2 + lh * len(lines)
img = Image.new("RGB", (w, h), BG)
d = ImageDraw.Draw(img)
d.rectangle([0, 0, w, bar], fill=BAR)
for i, c in enumerate([(237, 106, 94), (245, 191, 79), (98, 197, 84)]):
    d.ellipse([16 + i * 28, 12, 32 + i * 28, 28], fill=c)
d.text((w // 2, bar // 2), "bash", fill=(200, 200, 200), font=ImageFont.truetype(FONT, 20), anchor="mm")
y = bar + PAD
for t, col in lines:
    d.text((PAD, y), t, fill=col, font=font)
    y += lh
img.save(out)
print(out, img.size)
