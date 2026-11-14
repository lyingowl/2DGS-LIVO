#!/usr/bin/env python3
"""Compose A4 contact sheets from the saved 40/98 terminal renders."""
import json
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path('/home/zcyf/Project/2d-gaussian-splatting')
A4 = ROOT / 'output/stage_sota/gs_a4'
ARMS = ('M0', 'Q0', 'F0')
RES = {a: A4 / ('runs/%s/results/%s' % (a, a.lower())) for a in ARMS}
FIG = A4 / 'results/figures'
# A2 frozen worst5 (09,08,23,22,21) + C1 worst5 (23,28,20,26,21) + 26,28
FIXED = [8, 9, 20, 21, 22, 23, 26, 28]
PERSON16 = [1, 3, 8, 9, 10, 14, 15, 16, 21, 22, 23, 28, 29, 33, 34, 35]


def _img(path):
    return Image.open(path).convert('RGB')


def _label(im, text):
    out = Image.new('RGB', (im.width, im.height + 14), (0, 0, 0))
    out.paste(im, (0, 14))
    ImageDraw.Draw(out).text((3, 1), text, fill=(255, 255, 255))
    return out


def sheet(ordinals, out_path, cols_title):
    rows = []
    for ordn in ordinals:
        cells = []
        stem = 'fixed_%02d' % ordn
        cells.append(_label(_img(RES['M0'] / ('images/%s_gt.png' % stem)),
                            'GT %02d' % ordn))
        for arm in ARMS:
            cells.append(_label(_img(RES[arm] / ('images/%s_render.png' % stem)), arm))
        cells.append(_label(_img(RES['F0'] / ('images/%s_diff.png' % stem)), 'F0 |GT-R|'))
        cells.append(_label(_img(RES['M0'] / ('images/%s_personmask.png' % stem)), 'mask'))
        rows.append(cells)
    w = sum(c.width for c in rows[0])
    h = sum(max(c.height for c in r) for r in rows)
    canvas = Image.new('RGB', (w, h + 16), (0, 0, 0))
    ImageDraw.Draw(canvas).text((3, 2), cols_title, fill=(255, 255, 255))
    y = 16
    for r in rows:
        x = 0
        for c in r:
            canvas.paste(c, (x, y))
            x += c.width
        y += max(c.height for c in r)
    FIG.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)
    return out_path


def main():
    print(sheet(FIXED, FIG / 'contact_fixed_a4.jpg',
                'GT | M0 | Q0 | F0 | F0 diff | frozen person mask (dilate11)'))
    print(sheet(PERSON16, FIG / 'contact_person16_a4.jpg',
                'Person-16 frozen A2 identities (person_px>0)'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
