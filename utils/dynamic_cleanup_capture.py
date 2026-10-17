"""SVC-D7 limited before/after cleanup snapshot capture.

The recorder is default-off and is attached to the existing D6 cleanup success
point.  It copies the stable pre-prune Gaussian state and the real deletion mask
only for a small, pre-declared set of batches, then writes them on a background
thread.  It never stores an unbounded history and never prunes or changes the
cleanup decision.

Selection rules are fixed before the run:
  * one first successful batch in each person window (zero-mask fallback if the
    window only has consumed confirmed no-match batches);
  * one successful batch with the largest ROI-outside deletion count, ties by
    lower bag record index.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
from pathlib import Path

import numpy as np

STATE_TENSORS = ('_xyz', '_features_dc', '_features_rest', '_opacity',
                 '_scaling', '_rotation')


class SnapshotCandidate:
    __slots__ = ('groups', 'state', 'mask', 'meta')

    def __init__(self, groups, state, mask, meta):
        self.groups = list(groups)
        self.state = state
        self.mask = mask
        self.meta = dict(meta)


class CleanupSnapshotRecorder:
    def __init__(self, config_path):
        cfg = json.loads(Path(config_path).read_text())
        self.config_path = str(config_path)
        self.dir = Path(cfg['dir'])
        self.dir.mkdir(parents=True, exist_ok=True)
        self.max_snapshots = int(cfg.get('max_snapshots', 3))
        self.bag_origin = float(cfg['bag_origin_sec'])
        self.windows = list(cfg.get('person_windows', []))
        self.white_background = bool(cfg.get('white_background', False))
        self.selection_rule = cfg.get('selection_rule', '')
        self.groups = {row['name']: None for row in self.windows}
        self.groups['roi_out_max'] = None
        self._best_roi_out = -1
        self._best_version = None
        self._queue = queue.Queue()
        self._closed = False
        self._writes = []
        self._errors = []
        self._thread = threading.Thread(target=self._writer_loop,
                                        name='d7-snapshot-writer', daemon=True)
        self._thread.start()

    # ---- selection / capture --------------------------------------------
    def _person_groups(self, progress, n_match):
        out = []
        if progress is None:
            return out
        for row in self.windows:
            name = row['name']
            if not (float(row['start']) <= progress <= float(row['end'])):
                continue
            slot = self.groups.get(name)
            if slot is None:
                out.append(name)
            elif slot.get('success') is False and n_match > 0:
                out.append(name)
        return out

    def _roi_out_group(self, version, roi_out, n_match):
        if n_match <= 0:
            return []
        if (roi_out > self._best_roi_out
                or (roi_out == self._best_roi_out
                    and (self._best_version is None or version < self._best_version))):
            return ['roi_out_max']
        return []

    def consider(self, gaussians, mask, snapshot, row, iteration,
                 *, n_total, n_match, moving_match, static_match):
        bag_time = snapshot.get('bag_time_sec')
        progress = (None if bag_time is None
                    else float(bag_time) - self.bag_origin)
        roi_out = int(n_match) - int(moving_match) - int(static_match)
        groups = self._person_groups(progress, n_match)
        version = int(snapshot['version'])
        groups += self._roi_out_group(version, roi_out, n_match)
        groups = list(dict.fromkeys(groups))
        if not groups:
            return None
        state = {}
        for name in STATE_TENSORS:
            tensor = getattr(gaussians, name)
            state[name] = tensor.detach().cpu().contiguous().numpy().copy()
        mask = np.asarray(mask, dtype=bool).copy()
        meta = dict(
            schema='tmr-d7-cleanup-snapshot-v1',
            group=None,
            version=version,
            iteration=int(iteration),
            bag_time_sec=(None if bag_time is None else float(bag_time)),
            bag_progress_sec=progress,
            n_total=int(n_total),
            n_match=int(n_match),
            moving_match=int(moving_match),
            static_match=int(static_match),
            roi_out=int(roi_out),
            cells=(0 if not snapshot.get('cells') else len(snapshot['cells'])),
            confirmed_cells=([] if not snapshot.get('cells')
                             else np.asarray(snapshot['cells'], dtype=np.int64).tolist()),
            active_sh_degree=int(getattr(gaussians, 'active_sh_degree', 0)),
            max_sh_degree=int(getattr(gaussians, 'max_sh_degree', 3)),
            white_background=self.white_background,
            selection_rule=self.selection_rule,
            captured_unix=time.time(),
        )
        return SnapshotCandidate(groups, state, mask, meta)

    def commit(self, candidate, *, success):
        for group in candidate.groups:
            if group == 'roi_out_max' and not success:
                continue
            slot = dict(candidate.meta, group=group, success=bool(success),
                        selected_reason=('success_batch' if success
                                         else 'zero_mask_fallback'))
            self.groups[group] = slot
            if group == 'roi_out_max':
                self._best_roi_out = int(slot['roi_out'])
                self._best_version = int(slot['version'])
            self._queue.put((group, candidate.state, candidate.mask, slot))

    def discard(self, candidate):
        # CPU copies are released with the candidate; nothing reaches disk.
        return

    # ---- writer ---------------------------------------------------------
    def _writer_loop(self):
        while True:
            item = self._queue.get()
            if item is None:
                break
            group, state, mask, meta = item
            try:
                self._write(group, state, mask, meta)
            except Exception as exc:
                self._errors.append('%s: %s' % (group, exc))
        self._queue.task_done()

    def _write(self, group, state, mask, meta):
        out = self.dir / group
        out.mkdir(parents=True, exist_ok=True)
        state_path = out / 'state.npz'
        mask_path = out / 'mask.npy'
        tmp = out / 'state.npz.tmp.npz'
        np.savez(tmp, **state, mask=mask,
                 active_sh_degree=np.int64(meta['active_sh_degree']),
                 max_sh_degree=np.int64(meta['max_sh_degree']))
        os.replace(tmp, state_path)
        np.save(out / 'mask.npy.tmp.npy', mask)
        os.replace(out / 'mask.npy.tmp.npy', mask_path)
        payload = dict(meta, state_file=str(state_path),
                       mask_file=str(mask_path),
                       state_n=int(len(mask)),
                       delete_n=int(mask.sum()))
        tmp_json = out / 'meta.json.tmp'
        tmp_json.write_text(json.dumps(payload, indent=2, sort_keys=True) + '\n')
        os.replace(tmp_json, out / 'meta.json')
        self._writes.append(dict(group=group, version=meta['version'],
                                 state_n=len(mask), delete_n=int(mask.sum()),
                                 success=meta['success']))

    def close(self):
        if self._closed:
            return self.manifest()
        self._closed = True
        self._queue.put(None)
        self._thread.join(timeout=60.0)
        return self.manifest()

    def manifest(self):
        payload = dict(
            schema='tmr-d7-snapshot-manifest-v1',
            config_path=self.config_path,
            dir=str(self.dir),
            max_snapshots=self.max_snapshots,
            selection_rule=self.selection_rule,
            groups=self.groups,
            writes=self._writes,
            errors=self._errors,
            closed=self._closed,
        )
        (self.dir / 'manifest.json').write_text(
            json.dumps(payload, indent=2, sort_keys=True) + '\n')
        return payload
