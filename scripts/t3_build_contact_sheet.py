"""Build a labeled contact sheet of the T3-1 exported D-01 frames for user review."""
import sys, os
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from PIL import Image, ImageDraw, ImageFont

OUT = Path('output/stage3_annotation/frames')
GRID_COLS = 5
THUMB_W, THUMB_H = 320, 240
LABEL_H = 20
FONT_SIZE = 14

kfs = []
for p in sorted(OUT.glob('kf*_rgb.png')):
    kfs.append(int(p.name.split('_')[0][2:]))

n = len(kfs)
rows = (n + GRID_COLS - 1) // GRID_COLS
sheet = Image.new('RGB', (GRID_COLS * THUMB_W, rows * (THUMB_H + LABEL_H)), (30, 30, 30))
draw = ImageDraw.Draw(sheet)
try:
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf', FONT_SIZE)
except Exception:
    font = ImageFont.load_default()

for i, kf in enumerate(kfs):
    r, c = divmod(i, GRID_COLS)
    x, y = c * THUMB_W, r * (THUMB_H + LABEL_H)
    im = Image.open(OUT / f'kf{kf:06d}_rgb.png').resize((THUMB_W, THUMB_H))
    sheet.paste(im, (x, y))
    draw.rectangle([x, y + THUMB_H, x + THUMB_W, y + THUMB_H + LABEL_H], fill=(0, 0, 0))
    draw.text((x + 6, y + THUMB_H + 2), f'kf{kf}', fill=(255, 255, 255), font=font)

out = OUT / 'D01_contact_sheet.png'
sheet.save(out)
print(f'wrote {out} ({n} frames, {rows}x{GRID_COLS})')
