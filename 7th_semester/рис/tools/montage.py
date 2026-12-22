"""montage.py render_dir out.png — склеить страницы page-*.png в одну сетку."""
import sys, glob
from PIL import Image
files = sorted(glob.glob(sys.argv[1] + "/page-*.png"), key=lambda s: int(s.rsplit("-", 1)[1][:-4]))
ims = [Image.open(f) for f in files]
cols = min(len(ims), 4)
rows = (len(ims) + cols - 1) // cols
w, h = ims[0].size
sheet = Image.new("RGB", (cols * w + (cols - 1) * 6, rows * h + (rows - 1) * 6), "gray")
for i, im in enumerate(ims):
    sheet.paste(im, ((i % cols) * (w + 6), (i // cols) * (h + 6)))
sheet.save(sys.argv[2])
