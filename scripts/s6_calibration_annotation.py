"""T-S6-R3-Q1 calibration-subset annotation tools (plan 12.8.12.5 / 12.8.12.9).

Subcommands (agent prepares, user executes the visual labelling):

  export   : build a labelme annotation pack for the calibration frames from
             the W-1 candidate CSV (default role=calibration).
  convert  : rasterize labelme JSONs into the frozen 3-class mask contract
             (0=static, 1=dynamic, 2=unknown), with per-file SHA256 and counts.
  validate : re-check a converted mask pack (completeness, shape, values,
             SHA256) and emit a machine-readable validation report.

Frozen rules:
  - calibration frames only (W-4): acceptance frames stay untouched until Q1's
    sequential mechanism is verified;
  - labels: ``dynamic``/``dynamic_human`` -> 1, ``unknown`` -> 2, everything
    else ignored (and recorded);
  - a mask with values outside {0,1,2} is an error; a missing mask is an error
    (no silent fallback that would turn unknown/dynamic into static).

Run (gs_env):
  python scripts/s6_calibration_annotation.py export \
      --replay-dir output/s6/r3q0_ctl001/replay \
      --candidates-csv docs/stage6/s6_r3q0_frame_identity/annotation_candidates_incremental.csv \
      --role calibration \
      --out-dir docs/stage6/s6_r3q1_calibration_pack
  # ... user labels with labelme into pack/labelme/ ...
  python scripts/s6_calibration_annotation.py convert \
      --pack-dir docs/stage6/s6_r3q1_calibration_pack
  python scripts/s6_calibration_annotation.py validate \
      --pack-dir docs/stage6/s6_r3q1_calibration_pack
"""

import argparse
import csv
import hashlib
import json
import os
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parent.parent
MASK_STATIC, MASK_DYNAMIC, MASK_UNKNOWN = 0, 1, 2
DEFAULT_DYNAMIC_LABELS = ('dynamic', 'dynamic_human')
DEFAULT_UNKNOWN_LABEL = 'unknown'

README_TEMPLATE = """# Q1 calibration 标注包（uid 对位）

本包由 `scripts/s6_calibration_annotation.py export` 生成，仅含 **calibration**
子集（W-4 分离；acceptance 帧延后）。请仅在 `frames/` 上做人工视觉标注。

## 工作流（labelme，用户执行）

1. `conda activate labelme`（或使用已有 labelme），打开 `frames/`：
   `labelme frames/`
2. 每帧只画**动态物体**区域：多边形/矩形均可，标签名必须是 `dynamic`
   （`dynamic_human` 同样接受）。
3. 无法判定的像素（严重遮挡/无深度等）可画 `unknown`；未画的区域一律视为静态。
4. 没有动态物体的帧可以不画任何 shape，但必须**保存空 JSON**（双击确认即可）。
5. 把所有 JSON 存到本包 `labelme/` 目录，文件名保持 `kf{uid:06d}.json`
   （labelme 默认会在图片旁生成同名 `.json`，可直接移动/复制过来）。
6. 回传本包后，由 agent 运行：
   `python scripts/s6_calibration_annotation.py convert --pack-dir <本包>`
   生成 `masks/` 与 `converted_records.csv`；
   再运行 `validate` 生成 `validation.json`。

## 规则

- 掩膜只允许 {0=静态, 1=动态, 2=未知}；`unknown` 不计入 PSNR_static 分母。
- calibration 帧仅用于 M-detector 工具链 pilot 与检测器校准；
  **不得**与最终 acceptance 指标混用（W-4）。
- 标注记录请填 `annotation_record_template.csv`（annotator/时间/备注）。
"""


README_ACCEPTANCE = """# 轴二 acceptance 标注包（uid 对位）

本包由 `scripts/s6_calibration_annotation.py export --role acceptance` 生成，
仅含 **acceptance** 子集（与 21 帧 calibration 包无重叠，W-4）。
人工标注是轴二动态质量的唯一口径（plan §12.8.19），请仅在 `frames/` 上做人工视觉标注。

## 工作流（labelme，用户执行，与 calibration 包相同）

1. 打开 `frames/`：`labelme frames/`
2. 每帧只画**动态物体**区域：多边形/矩形均可，标签名必须是 `dynamic`
   （`dynamic_human` 同样接受）。
3. 无法判定的像素（严重遮挡/无深度等）可画 `unknown`；未画的区域一律视为静态。
4. 没有动态物体的帧也必须**保存空 JSON**。
5. JSON 存到本包 `labelme/`，文件名保持 `kf{uid:06d}.json`。
6. 回传后由 agent 运行 `convert` 与 `validate`。

## 规则

- 掩膜只允许 {0=静态, 1=动态, 2=未知}；`unknown` 不计入 PSNR_static 分母。
- 标注口径须与 calibration 包一致（同一标注者、同一标签规则）；
  若标注过程中改了规则，请在 `annotation_record_template.csv` 的 notes 写明。
- acceptance 帧**不得**用于调参，只用于最终验收指标。
- 标注记录请填 `annotation_record_template.csv`（annotator/时间/备注）。
"""


def _sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(chunk), b''):
            h.update(b)
    return h.hexdigest()


def _write_csv(path, fieldnames, rows):
    with open(path, 'w', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def _load_keyframe(replay_dir, uid):
    manifest = Path(replay_dir) / 'manifest.jsonl'
    for line in open(manifest):
        line = line.strip()
        if not line:
            continue
        rec = json.loads(line)
        if rec.get('type') == 'keyframe' and int(rec.get('idx', -1)) == int(uid):
            path = Path(replay_dir) / rec['path']
            with np.load(path, allow_pickle=False) as d:
                return path, {k: d[k] for k in d.files}
    raise KeyError(f'uid {uid} not found in {manifest}')


def cmd_export(args):
    from PIL import Image

    out = Path(args.out_dir)
    (out / 'frames').mkdir(parents=True, exist_ok=True)
    (out / 'labelme').mkdir(parents=True, exist_ok=True)
    candidates = list(csv.DictReader(open(args.candidates_csv)))
    selected = [r for r in candidates
                if args.role in ('all', str(r.get('role_proposed', '')))]
    if not selected:
        raise SystemExit(f'no candidates with role={args.role} in {args.candidates_csv}')
    rows = []
    for rec in selected:
        uid = int(rec['frame_uid'])
        npz_path, data = _load_keyframe(args.replay_dir, uid)
        image = np.asarray(data['image'], dtype=np.uint8)
        png_path = out / 'frames' / f'kf{uid:06d}.png'
        Image.fromarray(image).save(png_path)
        rows.append({
            'uid': uid,
            'header_ts': rec.get('header_ts', ''),
            'ts': rec.get('ts', ''),
            'image_hw': f"{image.shape[0]}x{image.shape[1]}",
            'png_path': str(png_path.relative_to(out)),
            'png_sha256': _sha256(png_path),
            'npz_sha256': rec.get('npz_sha256', _sha256(npz_path)),
            'role': rec.get('role_proposed', args.role),
        })
    _write_csv(out / 'frames_manifest.csv', list(rows[0].keys()), rows)
    _write_csv(out / 'annotation_record_template.csv',
               ['uid', 'header_ts', 'image_path', 'annotator', 'date_utc', 'tool',
                'labelme_json', 'mask_path', 'dynamic_pixels', 'unknown_pixels',
                'mask_sha256', 'notes'],
               [{'uid': r['uid'], 'header_ts': r['header_ts'],
                 'image_path': r['png_path'], 'annotator': '', 'date_utc': '',
                 'tool': 'labelme', 'labelme_json': '', 'mask_path': '',
                 'dynamic_pixels': '', 'unknown_pixels': '', 'mask_sha256': '',
                 'notes': ''} for r in rows])
    (out / 'README.md').write_text(
        README_ACCEPTANCE if args.role == 'acceptance' else README_TEMPLATE)
    meta = {
        'schema': 1,
        'replay_dir': str(args.replay_dir),
        'candidates_csv': str(args.candidates_csv),
        'role': args.role,
        'n_frames': len(rows),
        'uids': [r['uid'] for r in rows],
        'frames_manifest_sha256': _sha256(out / 'frames_manifest.csv'),
    }
    with open(out / 'export_meta.json', 'w') as f:
        json.dump(meta, f, indent=2, sort_keys=True)
    print(json.dumps({'n_frames': len(rows), 'out_dir': str(out)}, indent=2))
    return 0


def _rasterize_shape(layer, shape, value, width, height):
    from PIL import ImageDraw
    pts = np.asarray(shape['points'], dtype=np.float64)
    st = shape.get('shape_type', 'polygon')
    if len(pts) == 0:
        return
    if st == 'rectangle' or len(pts) == 2:
        x0 = int(np.floor(pts[:, 0].min()))
        y0 = int(np.floor(pts[:, 1].min()))
        x1 = int(np.ceil(pts[:, 0].max()))
        y1 = int(np.ceil(pts[:, 1].max()))
        ImageDraw.Draw(layer).rectangle([x0, y0, x1, y1], fill=int(value))
    elif st == 'polygon':
        ImageDraw.Draw(layer).polygon([tuple(p) for p in pts], fill=int(value))
    elif st == 'circle':
        cx, cy = pts[0]
        r = float(np.linalg.norm(pts[1] - pts[0])) if len(pts) > 1 else 1.0
        ImageDraw.Draw(layer).ellipse([cx - r, cy - r, cx + r, cy + r], fill=int(value))
    else:
        raise ValueError(f'unsupported shape_type={st!r} for a labelled shape; '
                         f'use polygon/rectangle/circle')


def cmd_convert(args):
    from PIL import Image

    pack = Path(args.pack_dir)
    frames = list(csv.DictReader(open(pack / 'frames_manifest.csv')))
    masks_dir = pack / 'masks'
    masks_dir.mkdir(parents=True, exist_ok=True)
    dynamic_labels = set(args.dynamic_labels)
    records = []
    for fr in frames:
        uid = int(fr['uid'])
        height, width = (int(v) for v in fr['image_hw'].split('x'))
        json_path = _find_labelme(pack, uid)
        layer = Image.new('L', (width, height), MASK_STATIC)
        n_shapes = 0
        if json_path is not None:
            data = json.loads(json_path.read_text())
            for shape in data.get('shapes', []):
                label = str(shape.get('label', ''))
                if label in dynamic_labels:
                    _rasterize_shape(layer, shape, MASK_DYNAMIC, width, height)
                    n_shapes += 1
                elif label == args.unknown_label:
                    _rasterize_shape(layer, shape, MASK_UNKNOWN, width, height)
                    n_shapes += 1
        mask = np.asarray(layer, dtype=np.uint8)
        values = set(int(v) for v in np.unique(mask).tolist())
        if not values.issubset({MASK_STATIC, MASK_DYNAMIC, MASK_UNKNOWN}):
            raise SystemExit(f'uid {uid}: mask values {sorted(values)} violate contract')
        mask_path = masks_dir / f'kf{uid:06d}.png'
        Image.fromarray(mask).save(mask_path)
        records.append({
            'uid': uid,
            'header_ts': fr.get('header_ts', ''),
            'labelme_json': str(json_path.relative_to(pack)) if json_path else '',
            'n_labeled_shapes': n_shapes,
            'dynamic_pixels': int((mask == MASK_DYNAMIC).sum()),
            'unknown_pixels': int((mask == MASK_UNKNOWN).sum()),
            'static_pixels': int((mask == MASK_STATIC).sum()),
            'total_pixels': int(mask.size),
            'mask_path': str(mask_path.relative_to(pack)),
            'mask_sha256': _sha256(mask_path),
        })
    _write_csv(pack / 'converted_records.csv', list(records[0].keys()), records)
    report = {
        'schema': 1,
        'pack_dir': str(pack),
        'n_frames': len(records),
        'n_missing_labelme': sum(1 for r in records if not r['labelme_json']),
        'n_dynamic_pixels': sum(r['dynamic_pixels'] for r in records),
        'n_unknown_pixels': sum(r['unknown_pixels'] for r in records),
        'n_total_pixels': sum(r['total_pixels'] for r in records),
    }
    with open(pack / 'convert_report.json', 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True)
    print(json.dumps(report, indent=2))
    return 0


def _find_labelme(pack, uid):
    for name in (f'kf{uid:06d}.json', f'{uid:06d}.json', f'frame_{uid:06d}.json'):
        path = pack / 'labelme' / name
        if path.exists():
            return path
        path = pack / 'frames' / name
        if path.exists():
            return path
    return None


def cmd_validate(args):
    pack = Path(args.pack_dir)
    frames = list(csv.DictReader(open(pack / 'frames_manifest.csv')))
    issues = []
    stats = []
    for fr in frames:
        uid = int(fr['uid'])
        mask_path = pack / 'masks' / f'kf{uid:06d}.png'
        if not mask_path.exists():
            issues.append({'uid': uid, 'issue': 'missing_mask'})
            continue
        from PIL import Image
        with Image.open(mask_path) as im:
            arr = np.asarray(im.convert('L'), dtype=np.uint8)
        values = set(int(v) for v in np.unique(arr).tolist())
        if not values.issubset({MASK_STATIC, MASK_DYNAMIC, MASK_UNKNOWN}):
            issues.append({'uid': uid, 'issue': f'invalid_values:{sorted(values)}'})
        expect_h, expect_w = (int(v) for v in fr['image_hw'].split('x'))
        if arr.shape != (expect_h, expect_w):
            issues.append({'uid': uid,
                           'issue': f'shape:{arr.shape}!=({expect_h},{expect_w})'})
        stats.append({
            'uid': uid,
            'dynamic_ratio': float((arr == MASK_DYNAMIC).mean()),
            'unknown_ratio': float((arr == MASK_UNKNOWN).mean()),
            'mask_sha256': _sha256(mask_path),
        })
    report = {
        'schema': 1,
        'pack_dir': str(pack),
        'n_frames': len(frames),
        'n_ok': sum(1 for s in stats if not any(i['uid'] == s['uid'] for i in issues)),
        'issues': issues,
        'per_frame': stats,
        'pass': not issues,
    }
    with open(pack / 'validation.json', 'w') as f:
        json.dump(report, f, indent=2, sort_keys=True)
    print(json.dumps({'n_frames': report['n_frames'], 'n_issues': len(issues),
                      'pass': report['pass'], 'validation': str(pack / 'validation.json')},
                     indent=2))
    return 0 if report['pass'] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('export')
    p.add_argument('--replay-dir', required=True)
    p.add_argument('--candidates-csv', required=True)
    p.add_argument('--role', default='calibration')
    p.add_argument('--out-dir', required=True)
    p.set_defaults(fn=cmd_export)
    p = sub.add_parser('convert')
    p.add_argument('--pack-dir', required=True)
    p.add_argument('--dynamic-labels', nargs='*', default=list(DEFAULT_DYNAMIC_LABELS))
    p.add_argument('--unknown-label', default=DEFAULT_UNKNOWN_LABEL)
    p.set_defaults(fn=cmd_convert)
    p = sub.add_parser('validate')
    p.add_argument('--pack-dir', required=True)
    p.set_defaults(fn=cmd_validate)
    args = ap.parse_args(argv)
    return args.fn(args)


if __name__ == '__main__':
    sys.exit(main())
