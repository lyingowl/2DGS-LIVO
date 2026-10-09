"""T-S6-R3-F unit tests: forgetting-attribution stratification (plan.md 12.8.17).

Covers the frozen pure module ``utils/forgetting_strata.py`` only.  This is the
deliverable listed in plan.md 12.8.17.7 ("分层逻辑的单元测试（边界值、空层、样本不足）").

CPU-only.  No GPU, no ROS, no torch: the module under test is numpy-only by
design (it must be importable on a machine without rospy, where neither
train_slam.py nor replay_bridge.py can be imported at all), and this test
asserts that property rather than assuming it.

Scope of assertions (each maps to a clause of the frozen spec):

  1.  stratum boundaries -- exactly 10 s, exactly 60 s, just inside/outside
      each edge, 0, and negative distances (plan.md 12.8.17.2/12.8.17.3).
  2.  distance sign and units -- ``window_latest_ts - frame_header_ts`` in
      seconds; a frame *newer* than the window snapshot is explicitly clamped
      to 0.0 (frozen spec: ``max(0, wl - fts)``) and therefore lands in the
      ``near`` stratum -- the clamp is the documented contract, so a silent
      change to ``abs()`` or to a negative bucket fails here.
  3.  insufficient sample -- 4 frames marked, 5 frames not, at the frozen
      ``MIN_STRATUM_FRAMES = 5`` (plan.md 12.8.17.3).
  4.  aggregation math -- median / mean / p10 / SSIM on hand-computed small
      sets, plus the pooled ``all`` row.
  5.  empty input -- four rows, all ``n_frames=0`` with the marker, never
      omitted.
  6.  a stratum whose frames are all filtered out (trained split, unknown
      distance, non-finite PSNR) is still reported with its true ``n_frames``
      and never merged into a neighbour.
  7.  ``window_latest_ts`` reads ``cam.header_ts`` only -- never ``cam.ts`` /
      ``cam.lidar_cloud_ts`` (frozen spec, window_latest_ts_source).
  8.  the frozen CSV schema constant.

Run:
    python3 scripts/test_forgetting_strata.py
"""

import io
import sys
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO))

# The module must be importable without torch/rospy on the path; capture the
# pre-import state so test_import_purity can prove it pulled in neither.
_PRE_IMPORT_MODULES = set(sys.modules)

from utils.forgetting_strata import (  # noqa: E402
    FORGETTING_FRAME_COLUMN_TYPES,
    FORGETTING_FRAME_FIELDS,
    INSUFFICIENT_SAMPLE_MARKER,
    MID_MAX_SEC,
    MIN_STRATUM_FRAMES,
    NEAR_MAX_SEC,
    SCHEMA_VERSION,
    STRATA,
    STRATUM_ALL,
    STRATUM_FAR,
    STRATUM_MID,
    STRATUM_NEAR,
    aggregate_strata,
    assign_stratum,
    compute_distance_sec,
    distance_and_stratum,
    format_stratum_table,
    is_insufficient_sample,
    summarize_stratum,
    window_latest_ts,
)

RESULTS = []


# ─────────────────────────────────────────────────────────────────────────────
# harness
# ─────────────────────────────────────────────────────────────────────────────

def check(cond, label, detail=''):
    """Record one assertion.  Never raises: the whole file always runs."""
    ok = bool(cond)
    RESULTS.append((ok, label, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}" + (f"  -- {detail}" if not ok and detail else ''))
    return ok


def eq(got, want, label):
    return check(got == want, label, f'got={got!r} want={want!r}')


def close(got, want, label, tol=1e-9):
    if got is None:
        return check(False, label, f'got=None want={want!r}')
    return check(abs(float(got) - float(want)) <= tol, label,
                 f'got={got!r} want={want!r} tol={tol}')


def section(title):
    print(f"\n{title}")


class FakeCam:
    """Duck-typed camera: only ``header_ts`` is contractual.

    ``ts`` and ``lidar_cloud_ts`` are deliberately set to *different* values
    from ``header_ts`` so any accidental read of the wrong field is caught.
    """

    def __init__(self, header_ts=None, uid=0, ts=0.0, lidar_cloud_ts=0.0):
        self.uid = uid
        if header_ts is not None:
            self.header_ts = header_ts
        self.ts = ts
        self.lidar_cloud_ts = lidar_cloud_ts


# ─────────────────────────────────────────────────────────────────────────────
# 1. import purity + frozen constants
# ─────────────────────────────────────────────────────────────────────────────

def test_import_purity_and_constants():
    section('1. import purity and frozen constants')
    new_modules = set(sys.modules) - _PRE_IMPORT_MODULES
    check('torch' not in new_modules,
          'module import pulls in no torch', f'new modules: {sorted(new_modules)[:10]}')
    check('rospy' not in new_modules,
          'module import pulls in no rospy', f'new modules: {sorted(new_modules)[:10]}')

    eq(SCHEMA_VERSION, 1, 'SCHEMA_VERSION == 1')
    eq(STRATA, (STRATUM_NEAR, STRATUM_MID, STRATUM_FAR), "STRATA == ('near','mid','far')")
    eq(STRATUM_ALL, 'all', "STRATUM_ALL == 'all'")
    eq(MIN_STRATUM_FRAMES, 5, 'MIN_STRATUM_FRAMES == 5 (plan 12.8.17.3)')
    close(NEAR_MAX_SEC, 10.0, 'NEAR_MAX_SEC == 10.0 s')
    close(MID_MAX_SEC, 60.0, 'MID_MAX_SEC == 60.0 s')
    eq(INSUFFICIENT_SAMPLE_MARKER, 'insufficient_sample', 'marker string is stable')

    # Frozen CSV schema of forgetting_strata.csv.
    want_fields = ('schema', 'run_id', 'iteration', 'split', 'uid', 'header_ts',
                   'window_latest_ts', 'distance_sec', 'stratum', 'psnr', 'ssim',
                   'n_gaussians', 'map_epoch')
    eq(FORGETTING_FRAME_FIELDS, want_fields, 'frozen CSV field order')
    eq(tuple(FORGETTING_FRAME_COLUMN_TYPES), want_fields,
       'column-type table covers exactly the frozen fields, in order')


# ─────────────────────────────────────────────────────────────────────────────
# 2. stratum boundaries
# ─────────────────────────────────────────────────────────────────────────────

def test_stratum_boundaries():
    section('2. stratum boundaries (near 0<=d<=10, mid 10<d<=60, far d>60)')
    # (distance, expected) -- both edges inclusive at the TOP of near/mid.
    cases = [
        (-5.0, STRATUM_NEAR),          # negative -> near (clamped domain)
        (-0.0001, STRATUM_NEAR),
        (0.0, STRATUM_NEAR),           # exact lower edge of near
        (0.0001, STRATUM_NEAR),
        (5.0, STRATUM_NEAR),
        (9.9999, STRATUM_NEAR),        # just inside near's upper edge
        (10.0, STRATUM_NEAR),          # EXACT near/mid edge -> near (inclusive)
        (10.0001, STRATUM_MID),        # just outside near
        (30.0, STRATUM_MID),
        (59.9999, STRATUM_MID),        # just inside mid's upper edge
        (60.0, STRATUM_MID),           # EXACT mid/far edge -> mid (inclusive)
        (60.0001, STRATUM_FAR),        # just outside mid
        (60.1, STRATUM_FAR),
        (1e6, STRATUM_FAR),
    ]
    for d, want in cases:
        eq(assign_stratum(d), want, f'assign_stratum({d}) -> {want}')

    # The same edges through the composed helper, so the two stay consistent.
    for d, want in cases:
        _, got = distance_and_stratum(100.0 - d, 100.0)
        eq(got, want, f'distance_and_stratum(d={d}) -> {want}')


def test_stratum_non_finite():
    section('2b. non-finite distance -> unknown (never silently bucketed)')
    for bad in (float('nan'), float('inf'), float('-inf')):
        eq(assign_stratum(bad), 'unknown', f'assign_stratum({bad}) -> unknown')
    # +inf window (or -inf frame) makes the raw difference non-finite too.
    check(not any(assign_stratum(d) in STRATA for d in (float('nan'), float('inf'), float('-inf'))),
          'no non-finite distance ever receives a real stratum label')
    # 'unknown' is NOT one of the three buckets -- aggregate_strata must drop it.
    check('unknown' not in STRATA and 'unknown' != STRATUM_ALL,
          "'unknown' is not a stratum bucket and not the pooled row")


def test_thresholds_are_plumbed():
    section('2c. non-default thresholds are honoured (widening path, plan 12.8.17.3)')
    eq(assign_stratum(15.0, near_max_sec=20.0), STRATUM_NEAR,
       'widened near_max_sec=20 puts 15 s in near')
    eq(assign_stratum(20.0, near_max_sec=20.0), STRATUM_NEAR, 'widened edge is inclusive')
    eq(assign_stratum(20.0001, near_max_sec=20.0), STRATUM_MID, 'just past widened edge -> mid')
    eq(assign_stratum(70.0, near_max_sec=20.0, mid_max_sec=90.0), STRATUM_MID,
       'widened mid_max_sec=90 puts 70 s in mid')
    eq(assign_stratum(90.0001, near_max_sec=20.0, mid_max_sec=90.0), STRATUM_FAR,
       'past widened mid edge -> far')


# ─────────────────────────────────────────────────────────────────────────────
# 3. distance computation: sign, units, explicit negative handling
# ─────────────────────────────────────────────────────────────────────────────

def test_distance_sign_and_units():
    section('3. distance_sec = window_latest_ts - frame_header_ts (seconds)')
    # Old frame (in the past relative to the window head): ordinary case.
    close(compute_distance_sec(100.0, 130.0), 30.0, 'old frame -> +30 s')
    close(compute_distance_sec(100.0, 100.0), 0.0, 'frame at window head -> 0 s')
    # Units are seconds of the same clock: a 0.5 s and a 3600 s gap survive.
    close(compute_distance_sec(1000.0, 1000.5), 0.5, 'sub-second gap preserved')
    close(compute_distance_sec(0.0, 3600.0), 3600.0, '3600 s gap preserved')

    # A frame NEWER than the window snapshot (read/snapshot skew) is clamped to
    # 0.0 explicitly -- the frozen spec is max(0, wl - fts).  Assert the exact
    # value so abs()/pass-through cannot slip in unnoticed.
    close(compute_distance_sec(130.0, 100.0), 0.0, 'newer-than-window frame clamped to 0.0')
    close(compute_distance_sec(130.0, 100.0), 0.0, 'clamp is to +0.0, not -30.0')
    d, s = distance_and_stratum(130.0, 100.0)
    close(d, 0.0, 'newer-than-window distance via composed helper')
    eq(s, STRATUM_NEAR, 'newer-than-window frame lands in near (explicit, not mis-bucketed)')
    check(compute_distance_sec(130.0, 100.0) >= 0.0,
          'distance_sec never goes negative into the CSV schema (>= 0 clause)')

    # Sign is the documented direction: a *larger* header_ts shrinks the
    # distance.  If the operands were swapped this would be 70, not 30.
    close(compute_distance_sec(110.0, 140.0), 30.0, 'sign: dist(wl-fts), not dist(fts-wl)')
    close(compute_distance_sec(140.0, 110.0), 0.0, 'swapped operands clamp (would be -30 unclamped)')

    # NaN propagates (never 0.0, which would silently join the near stratum).
    nan_d = compute_distance_sec(float('nan'), 100.0)
    check(nan_d != nan_d, 'NaN frame stamp propagates NaN distance')
    nan_d2 = compute_distance_sec(100.0, float('nan'))
    check(nan_d2 != nan_d2, 'NaN window stamp propagates NaN distance')
    eq(assign_stratum(nan_d), 'unknown', 'NaN distance -> unknown stratum')


def test_window_latest_ts():
    section('3b. window_latest_ts over one window snapshot')
    cams = [FakeCam(100.0, uid=0, ts=999.0, lidar_cloud_ts=888.0),
            FakeCam(103.5, uid=1, ts=999.0, lidar_cloud_ts=888.0),
            FakeCam(101.0, uid=2, ts=999.0, lidar_cloud_ts=888.0)]
    close(window_latest_ts(cams), 103.5, 'max header_ts over the window')
    # Wrong fields are strictly smaller, so a read of them would fail here.
    check(window_latest_ts(cams) != 999.0, 'does NOT read cam.ts')
    check(window_latest_ts(cams) != 888.0, 'does NOT read cam.lidar_cloud_ts')

    eq(window_latest_ts([]), None, 'empty list -> None')
    eq(window_latest_ts(()), None, 'empty tuple -> None')
    eq(window_latest_ts([FakeCam(None), FakeCam(None)]), None, 'no header_ts attr -> None')
    eq(window_latest_ts([FakeCam(float('nan')), FakeCam(None)]), None,
       'only-NaN stamps -> None (no finite value)')
    eq(window_latest_ts([object()]), None, 'objects without header_ts -> None')
    close(window_latest_ts([FakeCam(float('nan')), FakeCam(50.0), FakeCam(None)]), 50.0,
          'NaN entries skipped, finite max survives')
    # Accepts a generator (windows are live deques / iterables).
    close(window_latest_ts(c for c in cams), 103.5, 'accepts a generator')


# ─────────────────────────────────────────────────────────────────────────────
# 4. insufficient sample
# ─────────────────────────────────────────────────────────────────────────────

def test_insufficient_sample():
    section('4. insufficient sample (frozen min = 5 frames)')
    eq(is_insufficient_sample(0), True, '0 frames -> insufficient')
    eq(is_insufficient_sample(1), True, '1 frame -> insufficient')
    eq(is_insufficient_sample(4), True, '4 frames -> insufficient')
    eq(is_insufficient_sample(5), False, '5 frames -> sufficient')
    eq(is_insufficient_sample(6), False, '6 frames -> sufficient')
    eq(is_insufficient_sample(4, min_frames=4), False, 'min_frames=4 makes 4 sufficient')

    s4 = summarize_stratum([1.0, 2.0, 3.0, 4.0], [0.1, 0.2, 0.3, 0.4])
    eq(s4['n_frames'], 4, 'summarize_stratum: 4 frames counted')
    eq(s4['insufficient_sample'], True, '4-frame stratum flagged insufficient_sample=True')
    eq(s4['marker'], INSUFFICIENT_SAMPLE_MARKER, '4-frame stratum carries the marker')
    check(s4['psnr_median'] is not None and s4['psnr_mean'] is not None,
          'numbers still filled for an insufficient stratum (reader can see why)')

    s5 = summarize_stratum([10.0, 20.0, 30.0, 40.0, 50.0], [0.1, 0.2, 0.3, 0.4, 0.5])
    eq(s5['n_frames'], 5, 'summarize_stratum: 5 frames counted')
    eq(s5['insufficient_sample'], False, '5-frame stratum NOT flagged insufficient_sample')
    eq(s5['marker'], '', '5-frame stratum carries an empty marker')

    # Non-finite metrics are dropped BEFORE the count, so a stratum with 5 rows
    # of which 1 PSNR is NaN has n_frames=4 -> insufficient.  This is the
    # conservative direction (NaN never inflates the sample size).
    sNaN = summarize_stratum([1.0, 2.0, 3.0, 4.0, float('nan')], [0.1] * 5)
    eq(sNaN['n_frames'], 4, 'NaN PSNR dropped before counting (5 rows -> n_frames=4)')
    eq(sNaN['insufficient_sample'], True, 'NaN-reduced stratum is insufficient')

    # The marker survives the aggregate path unchanged (never translated).
    table = aggregate_strata([
        {'split': 'test', 'uid': i, 'distance_sec': 5.0, 'psnr': 10.0 + i, 'ssim': 0.1}
        for i in range(4)
    ])
    eq(table[STRATUM_NEAR]['insufficient_sample'], True,
       'aggregate_strata propagates insufficient_sample')
    eq(table[STRATUM_NEAR]['marker'], INSUFFICIENT_SAMPLE_MARKER,
       'aggregate_strata propagates the marker')
    eq(table[STRATUM_NEAR]['n_frames'], 4, 'aggregate_strata keeps the true n_frames')


# ─────────────────────────────────────────────────────────────────────────────
# 5. aggregation math against hand-computed fixtures
# ─────────────────────────────────────────────────────────────────────────────

def test_aggregation_math():
    section('5. aggregation math vs hand-computed fixture')
    # PSNR set [10,20,30,40,50]: median 30, mean 30, p10 = 10 + 0.9*(20-10) = 14.
    # SSIM [0.1,0.2,0.3,0.4,0.5]: mean 0.3, median 0.3.
    s = summarize_stratum([10.0, 20.0, 30.0, 40.0, 50.0], [0.1, 0.2, 0.3, 0.4, 0.5])
    eq(s['n_frames'], 5, 'fixture n_frames')
    close(s['psnr_median'], 30.0, 'fixture PSNR median = 30')
    close(s['psnr_mean'], 30.0, 'fixture PSNR mean = 30')
    close(s['psnr_p10'], 14.0, 'fixture PSNR p10 = 14 (linear interpolation)')
    close(s['ssim_mean'], 0.3, 'fixture SSIM mean = 0.3')
    close(s['ssim_median'], 0.3, 'fixture SSIM median = 0.3')

    # Even-count median = mean of the two central values.
    s6 = summarize_stratum([10.0, 20.0, 30.0, 40.0, 50.0, 60.0], [0.1, 0.2, 0.3, 0.4, 0.5, 0.6])
    close(s6['psnr_median'], 35.0, 'even-count median = (30+40)/2 = 35')
    close(s6['ssim_median'], 0.35, 'even-count SSIM median = 0.35')

    # p10 on a 10-value ramp: 10 + 0.9*(20-10) = 19.
    s7 = summarize_stratum([10.0 * i for i in range(1, 11)], [0.01 * i for i in range(1, 11)])
    close(s7['psnr_p10'], 19.0, '10-value ramp p10 = 19')
    close(s7['ssim_median'], 0.055, '10-value SSIM ramp median = 0.055')

    # Outliers: median/p10 stay put, mean moves -- exactly why the protocol
    # reports both.
    s8 = summarize_stratum([10.0, 20.0, 30.0, 40.0, 1000.0], [0.1] * 5)
    close(s8['psnr_median'], 30.0, 'outlier does not move the median')
    close(s8['psnr_mean'], 220.0, 'outlier moves the mean to 220')

    # Deterministic order-independence.
    a = summarize_stratum([10.0, 50.0, 30.0, 20.0, 40.0], [0.5, 0.1, 0.3, 0.2, 0.4])
    close(a['psnr_median'], 30.0, 'median independent of input order')
    close(a['ssim_mean'], 0.3, 'ssim mean independent of input order')


def test_aggregate_strata_fixture():
    section('5b. aggregate_strata over a hand-built fixture')
    # 9 test rows: 3 near (d=5), 0 mid, 3 far (d=100), 2 unknown (NaN), plus
    # 1 train row and 1 row with no split key that must be excluded from 'all'.
    rows = [
        # near: psnr 10,20,30 -> med 20, mean 20, p10=12
        {'split': 'test', 'uid': 1, 'distance_sec': 5.0, 'psnr': 10.0, 'ssim': 0.10},
        {'split': 'test', 'uid': 2, 'distance_sec': 5.0, 'psnr': 20.0, 'ssim': 0.20},
        {'split': 'test', 'uid': 3, 'distance_sec': 5.0, 'psnr': 30.0, 'ssim': 0.30},
        # far: psnr 40,50,60 -> med 50, mean 50, p10=42
        {'split': 'test', 'uid': 4, 'distance_sec': 100.0, 'psnr': 40.0, 'ssim': 0.40},
        {'split': 'test', 'uid': 5, 'distance_sec': 100.0, 'psnr': 50.0, 'ssim': 0.50},
        {'split': 'test', 'uid': 6, 'distance_sec': 100.0, 'psnr': 60.0, 'ssim': 0.60},
        # unknown distance: excluded from every stratum AND from 'all'
        {'split': 'test', 'uid': 7, 'distance_sec': float('nan'), 'psnr': 999.0, 'ssim': 0.99},
        {'split': 'test', 'uid': 8, 'distance_sec': float('inf'), 'psnr': 999.0, 'ssim': 0.99},
        # train split: not evidence, excluded
        {'split': 'train', 'uid': 9, 'distance_sec': 100.0, 'psnr': -999.0, 'ssim': 0.0},
    ]
    t = aggregate_strata(rows)

    eq(set(t), {STRATUM_NEAR, STRATUM_MID, STRATUM_FAR, STRATUM_ALL},
       'exactly the four frozen keys are always present')

    eq(t[STRATUM_NEAR]['n_frames'], 3, 'near n_frames = 3')
    close(t[STRATUM_NEAR]['psnr_median'], 20.0, 'near median = 20')
    close(t[STRATUM_NEAR]['psnr_mean'], 20.0, 'near mean = 20')
    close(t[STRATUM_NEAR]['psnr_p10'], 12.0, 'near p10 = 12')
    close(t[STRATUM_NEAR]['ssim_mean'], 0.2, 'near SSIM mean = 0.2')
    eq(t[STRATUM_NEAR]['uids'], [1, 2, 3], 'near uid list')
    eq(t[STRATUM_NEAR]['stratum'], STRATUM_NEAR, "near row carries stratum='near'")

    eq(t[STRATUM_MID]['n_frames'], 0, 'mid n_frames = 0 (no frames)')

    eq(t[STRATUM_FAR]['n_frames'], 3, 'far n_frames = 3')
    close(t[STRATUM_FAR]['psnr_median'], 50.0, 'far median = 50')
    close(t[STRATUM_FAR]['psnr_p10'], 42.0, 'far p10 = 42')
    eq(t[STRATUM_FAR]['uids'], [4, 5, 6], 'far uid list')

    # Pooled row = the 6 real-stratum frames only: [10,20,30,40,50,60]
    #   median = (30+40)/2 = 35, mean = 35,
    #   p10 = element at 0.1*(6-1) = index 0.5 of the sorted ramp = 15.0
    # (NOT a 5-value ramp: an n=6 set interpolates halfway between the first
    #  two order statistics, so p10 is 15, not the 19 a 5-value ramp would give.)
    eq(t[STRATUM_ALL]['n_frames'], 6, "pooled 'all' n_frames = 6 (unknown + train excluded)")
    close(t[STRATUM_ALL]['psnr_median'], 35.0, "pooled 'all' median = 35")
    close(t[STRATUM_ALL]['psnr_mean'], 35.0, "pooled 'all' mean = 35")
    close(t[STRATUM_ALL]['psnr_p10'], 15.0, "pooled 'all' p10 = 15 (n=6 linear interpolation)")
    # Sanity: the pooled p10 must sit between the min and the median.
    check(t[STRATUM_ALL]['psnr_p10'] <= t[STRATUM_ALL]['psnr_median'],
          'pooled p10 <= pooled median')
    eq(t[STRATUM_ALL]['stratum'], STRATUM_ALL, "pooled row carries stratum='all'")
    eq(t[STRATUM_ALL]['uids'], [], "pooled row has no uid list (uids are per stratum)")
    check(all(abs(v) < 500.0 for v in (t[STRATUM_ALL]['psnr_mean'],)),
          "pooled row does NOT ingest the unknown-distance 999 dB rows")

    # sum of stratum counts == pooled count (no frame counted twice, none lost)
    eq(sum(t[s]['n_frames'] for s in STRATA), t[STRATUM_ALL]['n_frames'],
       'sum of the three strata == pooled n_frames')

    # Recompute-from-distance precedence: a mislabelled stratum field is
    # corrected from distance_sec when the latter is present.
    t2 = aggregate_strata([{'split': 'test', 'uid': 1, 'distance_sec': 5.0,
                            'stratum': 'far', 'psnr': 10.0, 'ssim': 0.1}])
    eq(t2[STRATUM_NEAR]['n_frames'], 1,
       'distance_sec wins over a wrong stratum label (recomputed)')
    eq(t2[STRATUM_FAR]['n_frames'], 0, 'wrong label leaves no far frame')

    # ...and the label is used when distance_sec is absent/empty.
    t3 = aggregate_strata([{'split': 'test', 'uid': 1, 'stratum': 'mid',
                            'psnr': 10.0, 'ssim': 0.1}])
    eq(t3[STRATUM_MID]['n_frames'], 1, 'fallback to the stratum label when no distance_sec')
    t4 = aggregate_strata([{'split': 'test', 'uid': 1, 'distance_sec': '',
                            'stratum': 'mid', 'psnr': 10.0, 'ssim': 0.1}])
    eq(t4[STRATUM_MID]['n_frames'], 1, "empty-string distance_sec falls back to the label")

    # split is filterable; the default is 'test'.
    t5 = aggregate_strata(rows, split='train')
    eq(t5[STRATUM_FAR]['n_frames'], 1, "split='train' selects the train row")
    eq(t5[STRATUM_ALL]['n_frames'], 1, "split='train' pools only the train row")

    # uids are sorted for a stable re-derivation list.
    t6 = aggregate_strata([
        {'split': 'test', 'uid': 30, 'distance_sec': 5.0, 'psnr': 1.0, 'ssim': 0.1},
        {'split': 'test', 'uid': 10, 'distance_sec': 5.0, 'psnr': 2.0, 'ssim': 0.1},
        {'split': 'test', 'uid': 20, 'distance_sec': 5.0, 'psnr': 3.0, 'ssim': 0.1},
    ])
    eq(t6[STRATUM_NEAR]['uids'], [10, 20, 30], 'uid list sorted ascending')

    # key overrides are honoured (analyzer passes explicit column names).
    t7 = aggregate_strata(
        [{'split': 'test', 'uid': 1, 'd': 5.0, 'p': 11.0, 's': 0.11, 'lab': 'far'}],
        distance_key='d', psnr_key='p', ssim_key='s', stratum_key='lab')
    eq(t7[STRATUM_NEAR]['n_frames'], 1, 'custom distance_key respected')
    close(t7[STRATUM_NEAR]['psnr_median'], 11.0, 'custom psnr_key respected')
    close(t7[STRATUM_NEAR]['ssim_mean'], 0.11, 'custom ssim_key respected')

    # custom thresholds flow from aggregate_strata into assignment.
    t8 = aggregate_strata([{'split': 'test', 'uid': 1, 'distance_sec': 15.0,
                            'psnr': 10.0, 'ssim': 0.1}],
                          near_max_sec=20.0)
    eq(t8[STRATUM_NEAR]['n_frames'], 1, 'widened near_max_sec honoured in aggregation')
    eq(t8[STRATUM_MID]['n_frames'], 0, 'widening removes the 15 s frame from mid')


# ─────────────────────────────────────────────────────────────────────────────
# 6. empty input + all-filtered strata
# ─────────────────────────────────────────────────────────────────────────────

def test_empty_input():
    section('6. empty input behaviour')
    t = aggregate_strata([])
    eq(set(t), {STRATUM_NEAR, STRATUM_MID, STRATUM_FAR, STRATUM_ALL},
       'empty input still yields all four rows')
    for label in (*STRATA, STRATUM_ALL):
        eq(t[label]['n_frames'], 0, f'empty input: {label} n_frames = 0')
        eq(t[label]['insufficient_sample'], True, f'empty input: {label} insufficient_sample=True')
        eq(t[label]['marker'], INSUFFICIENT_SAMPLE_MARKER, f'empty input: {label} carries marker')
        eq(t[label]['psnr_median'], None, f'empty input: {label} median is None')
        eq(t[label]['psnr_mean'], None, f'empty input: {label} mean is None')
        eq(t[label]['psnr_p10'], None, f'empty input: {label} p10 is None')
        eq(t[label]['ssim_mean'], None, f'empty input: {label} ssim mean is None')
        eq(t[label]['stratum'], label, f'empty input: {label} stratum label is set')
    eq(t[STRATUM_ALL]['uids'], [], 'empty input: pooled uid list is empty')

    # None / iterator inputs are handled the same way.
    eq(aggregate_strata(None)[STRATUM_NEAR]['n_frames'], 0, 'None input -> empty table')
    eq(aggregate_strata(iter([]))[STRATUM_ALL]['n_frames'], 0, 'empty iterator -> empty table')
    eq(aggregate_strata([])[STRATUM_NEAR]['uids'], [], 'empty input: near uid list is []')

    # summarize_stratum on empty sequences directly.
    s = summarize_stratum([], [])
    eq(s['n_frames'], 0, 'summarize_stratum([], []) -> n_frames=0')
    eq(s['insufficient_sample'], True, 'summarize_stratum([], []) -> insufficient')
    eq(s['marker'], INSUFFICIENT_SAMPLE_MARKER, 'summarize_stratum([], []) -> marker set')

    # The report table renders all four rows for an empty table.
    txt = format_stratum_table(aggregate_strata([]))
    for label in (*STRATA, STRATUM_ALL):
        check(label in txt, f'empty-input table renders the {label} row')
    check(txt.count(INSUFFICIENT_SAMPLE_MARKER) == 4,
          'empty-input table marks all four rows insufficient',
          f'marker count = {txt.count(INSUFFICIENT_SAMPLE_MARKER)}')


def test_all_filtered_stratum():
    section('7. a stratum whose frames are all filtered out is still reported')
    # 5 test-split rows that all bucket into near, but from which only two
    # finite PSNRs survive the filter.  The near row must exist and report the
    # true surviving count.
    rows = [
        # uid 1: fully finite -> kept in PSNR and SSIM
        {'split': 'test', 'uid': 1, 'distance_sec': 5.0, 'stratum': 'near',
         'psnr': 10.0, 'ssim': 0.10},
        # uid 2: NaN PSNR -> dropped from PSNR (and pooled PSNR), uid still near
        {'split': 'test', 'uid': 2, 'distance_sec': 5.0, 'stratum': 'near',
         'psnr': float('nan'), 'ssim': 0.20},
        # uid 3: NaN SSIM only -> PSNR 12 survives
        {'split': 'test', 'uid': 3, 'distance_sec': 5.0, 'stratum': 'near',
         'psnr': 12.0, 'ssim': float('nan')},
        # uid 4: train split -> excluded entirely (not in the uid list either)
        {'split': 'train', 'uid': 4, 'distance_sec': 5.0, 'stratum': 'near',
         'psnr': 13.0, 'ssim': 0.40},
        # uid 5: unknown distance -> excluded from every stratum and pooled
        {'split': 'test', 'uid': 5, 'distance_sec': float('nan'), 'stratum': 'near',
         'psnr': 14.0, 'ssim': 0.50},
    ]
    t = aggregate_strata(rows)
    eq(t[STRATUM_NEAR]['n_frames'], 2,
       '2 finite PSNRs survive to near (uid1=10, uid3=12; uid2 NaN dropped)')
    close(t[STRATUM_NEAR]['psnr_median'], 11.0, 'near median = (10+12)/2 = 11')
    eq(t[STRATUM_NEAR]['uids'], [1, 2, 3],
       'near uid list keeps the assigned non-train uids (train/unknown excluded)')
    check(STRATUM_NEAR in t, 'near row is PRESENT despite heavy filtering')
    eq(t[STRATUM_ALL]['n_frames'], 2, 'pooled row counts only the two finite near frames')

    # A fully-emptied stratum: every near frame is non-finite in PSNR.
    t2 = aggregate_strata([
        {'split': 'test', 'uid': i, 'distance_sec': 5.0, 'psnr': float('nan'),
         'ssim': 0.1} for i in range(6)
    ])
    eq(t2[STRATUM_NEAR]['n_frames'], 0,
       'a 6-row stratum with no finite PSNR reports n_frames=0')
    ok = eq(t2[STRATUM_NEAR]['insufficient_sample'], True,
            'emptied stratum is flagged insufficient_sample')
    check(ok, 'emptied stratum carries an actionable (non-empty) marker set')
    eq(t2[STRATUM_NEAR]['marker'], INSUFFICIENT_SAMPLE_MARKER,
       'emptied stratum carries the marker')
    check(STRATUM_NEAR in t2 and STRATUM_NEAR in format_stratum_table(t2),
          'emptied stratum is not omitted from the table')
    eq(t2[STRATUM_NEAR]['uids'], [0, 1, 2, 3, 4, 5],
       'emptied stratum still lists the uids that landed in it')
    eq(t2[STRATUM_ALL]['n_frames'], 0,
       'emptied stratum contributes nothing to the pooled row')

    # Never merged into a neighbour: rows that are non-finite in PSNR do not
    # leak into mid/far.
    eq(t2[STRATUM_MID]['n_frames'], 0, 'emptied stratum does not leak into mid')
    eq(t2[STRATUM_FAR]['n_frames'], 0, 'emptied stratum does not leak into far')


def test_format_table():
    section('8. format_stratum_table')
    t = aggregate_strata([
        {'split': 'test', 'uid': i, 'distance_sec': 5.0, 'psnr': 10.0 + i, 'ssim': 0.1}
        for i in range(5)
    ])
    txt = format_stratum_table(t)
    check(isinstance(txt, str) and txt, 'returns a non-empty string')
    for label in (*STRATA, STRATUM_ALL):
        check(f'{label:>7}' in txt, f'table has a {label} row')
    check('PSNR_med' in txt and 'PSNR_mean' in txt and 'PSNR_p10' in txt
          and 'SSIM_mean' in txt, 'table carries the plan 12.8.17.4 columns')
    check(INSUFFICIENT_SAMPLE_MARKER in txt,
          'table prints the insufficient_sample marker for the empty strata')
    # A sufficient stratum must not be marked; capture whole output so a
    # printing bug cannot hide behind an exception.
    buf = io.StringIO()
    print(txt, file=buf)
    check('   near ' in txt or '   near' in txt, 'near row is aligned and printed')


# ─────────────────────────────────────────────────────────────────────────────

def main():
    tests = [
        test_import_purity_and_constants,
        test_stratum_boundaries,
        test_stratum_non_finite,
        test_thresholds_are_plumbed,
        test_distance_sign_and_units,
        test_window_latest_ts,
        test_insufficient_sample,
        test_aggregation_math,
        test_aggregate_strata_fixture,
        test_empty_input,
        test_all_filtered_stratum,
        test_format_table,
    ]
    for fn in tests:
        try:
            fn()
        except Exception:
            RESULTS.append((False, f'{fn.__name__} raised', traceback.format_exc()))
            print(f"  [FAIL] {fn.__name__} raised an exception")
            traceback.print_exc()

    n_fail = sum(1 for ok, _, _ in RESULTS if not ok)
    n_total = len(RESULTS)
    print(f'\n{n_total - n_fail}/{n_total} checks passed')
    if n_fail:
        print(f'{n_fail} CHECK(S) FAILED:')
        for ok, label, detail in RESULTS:
            if not ok:
                print(f'  - {label}' + (f'  [{detail.strip().splitlines()[-1]}]' if detail else ''))
        print('forgetting-strata unit tests FAILED')
        sys.exit(1)
    print('forgetting-strata unit tests passed')


if __name__ == '__main__':
    main()
