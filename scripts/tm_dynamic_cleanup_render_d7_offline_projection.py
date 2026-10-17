#!/usr/bin/env python3
"""SVC-D7 pre-run offline projection from the existing D6 cleanup log.

This does not render Gaussians and does not pretend that confirmed coverage is
the exact set of deleted points.  It joins the D6 cleanup version to the same
D5 detector frame and projects that version's confirmed cells/points onto the
nearest source RGB using the original bag pose and calibration.
"""
from __future__ import annotations

import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'scripts')]

from tm_dynamic_cleanup_render_d7_common import (  # noqa: E402
    BAG, load_calib, load_label_rgb, project, read_bag_index, rgb_near, w2c_at,
)

D6 = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_d6/attempts/attempt_20261025T122606Z'
D7 = ROOT / 'output/s6/tmr_preflight/dynamic_cleanup_render_d7'
ROI_JSON = D7 / 'rois_d7.json'
OUT = D7 / 'offline_projection'


def rows(path):
    return list(csv.DictReader(open(path)))


def draw_text(draw, xy, text, font, fill=(255, 255, 255), stroke=2):
    draw.text(xy, text, font=font, fill=fill, stroke_width=stroke,
              stroke_fill=(0, 0, 0))


def main():
    cleanup = rows(D6 / 'ctl_s0/model/dynamic_cleanup_log.csv')
    best = None
    for row in cleanup:
        deleted = int(row['n_deleted'] or 0)
        if deleted <= 0:
            continue
        out = deleted - int(row['moving_roi_match'] or 0) - int(row['static_roi_match'] or 0)
        candidate = dict(version=int(row['version']), iteration=int(row['iteration']),
                         deleted=deleted, moving=int(row['moving_roi_match'] or 0),
                         static=int(row['static_roi_match'] or 0), roi_out=out)
        if (best is None or out > best['roi_out']
                or (out == best['roi_out'] and candidate['version'] < best['version'])):
            best = candidate
    if best is None:
        raise SystemExit('no successful D6 cleanup batch')
    frame = None
    for line in open(D6 / 'detector/node_frames.jsonl'):
        row = json.loads(line)
        if row.get('source', {}).get('bag_record_index') == best['version']:
            frame = row
            break
    if frame is None:
        raise SystemExit('no detector frame for version %s' % best['version'])

    rois = json.loads(ROI_JSON.read_text())
    K, T_lc, T_il = load_calib()
    index = read_bag_index(want_rgb=True)
    ts = float(frame['source'].get('bag_time_sec') or frame['header_ts'])
    rgb, rgb_ts = rgb_near(index, ts)
    if rgb is None:
        raise SystemExit('no RGB near %.6f' % ts)
    w2c = w2c_at(index, K, T_lc, T_il, ts)
    points = np.asarray(frame.get('confirmed_points') or [], dtype=np.float64).reshape(-1, 3)
    uv, z, valid = project(points, w2c, K)

    img = Image.fromarray(rgb).convert('RGB')
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 10)
        small = ImageFont.truetype('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc', 9)
    except OSError:
        font = ImageFont.load_default()
        small = font

    # Fixed world ROI outlines (green moving spheres, yellow static box).
    for roi in rois['moving_rois']:
        # Person ROIs are valid only near their own label time; drawing them at
        # an unrelated batch time would be misleading.
        if abs(ts - float(roi['label_header_ts'])) > 1.0:
            continue
        c = np.asarray(roi['center'], dtype=np.float64)[None, :]
        cuv, cz, cok = project(c, w2c, K)
        if cok[0]:
            r = max(6.0, K['fx'] * float(roi['radius']) / max(cz[0], 1e-6))
            x, y = cuv[0]
            draw.ellipse((x - r, y - r, x + r, y + r), outline=(0, 255, 0), width=2)
            draw_text(draw, (x + r + 2, y - 8), 'moving uid %d' % roi['uid'], small)
    box = np.asarray(rois['static_roi']['box'], dtype=np.float64)
    corners = np.array([[box[0, i], box[1, j], box[2, k]]
                        for i in (0, 1) for j in (0, 1) for k in (0, 1)])
    cuv, cz, cok = project(corners, w2c, K)
    if cok.any():
        x0, y0 = cuv[cok].min(axis=0)
        x1, y1 = cuv[cok].max(axis=0)
        draw.rectangle((x0, y0, x1, y1), outline=(255, 220, 0), width=2)
        draw_text(draw, (x0 + 2, y0 + 2), 'static box', small, (255, 220, 0))

    n_valid = int(valid.sum())
    for (x, y), ok in zip(uv, valid):
        if not ok:
            continue
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), outline=(255, 40, 40), width=2)
        draw.line((x - 4, y, x + 4, y), fill=(255, 40, 40), width=1)
        draw.line((x, y - 4, x, y + 4), fill=(255, 40, 40), width=1)
    draw_text(draw, (4, 4),
              'D6 offline projection  v%d iter%d' % (best['version'], best['iteration']), font)
    draw_text(draw, (4, 17),
              'batch deleted %d | moving %d | static %d | ROI-out %d' %
              (best['deleted'], best['moving'], best['static'], best['roi_out']), small)
    draw_text(draw, (4, 29),
              'red=confirmed coverage, NOT all deleted xyz; yellow=static box', small)
    draw_text(draw, (4, 41),
              'ts %.3f  visible confirmed %d/%d' % (ts, n_valid, len(points)), small)

    OUT.mkdir(parents=True, exist_ok=True)
    png = OUT / ('roi_out_max_version_%d.png' % best['version'])
    img.save(png)
    payload = dict(
        schema='tmr-d7-offline-projection-v1',
        source_cleanup=str(D6 / 'ctl_s0/model/dynamic_cleanup_log.csv'),
        source_detector=str(D6 / 'detector/node_frames.jsonl'),
        selection='max successful batch by deleted-minus-moving-minus-static; '
                  'ties by lower bag record index; fixed before D7 run',
        batch=best, cloud_header_ts=ts, rgb_ts=rgb_ts,
        confirmed_points=int(len(points)), confirmed_visible=int(n_valid),
        confirmed_cells=int(frame.get('counts', {}).get('n_confirmed_cells', 0)),
        png=str(png), note='confirmed coverage is not per-deleted-point xyz; '
                           'old D6 log has no per-deleted Gaussian positions',
    )
    (OUT / 'projection.json').write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
    print(json.dumps(payload, indent=2, sort_keys=True))
    return payload


if __name__ == '__main__':
    main()
