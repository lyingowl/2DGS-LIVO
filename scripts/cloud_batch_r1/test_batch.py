"""Exercise live provider thresholds and region accounting with a CPU-only map."""

import json
from pathlib import Path
import queue
import sys
import tempfile
import threading
from types import SimpleNamespace

import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scene import PointCloudProvider


class Model:
    def __init__(self):
        self.get_xyz = torch.empty((0, 3))
        self.cap = 300
        self.attempt_sizes = []

    def create_from_pcd(self, cloud, extent):
        self.get_xyz = torch.from_numpy(cloud.points.copy())

    def training_setup(self, args):
        pass

    def extend_xyz(self, cloud, extent, args):
        self.attempt_sizes.append(len(cloud.points))
        headroom = max(0, self.cap - len(self.get_xyz))
        self.get_xyz = torch.cat((self.get_xyz, torch.from_numpy(cloud.points[:headroom])))


def exercise(threshold, lockfree):
    effective = threshold or 500
    with tempfile.TemporaryDirectory() as tmp:
        model = Model()
        options = SimpleNamespace(model_path=tmp, cloud_batch_min_points=threshold)
        provider = PointCloudProvider(
            queue.Queue(), model, threading.RLock(), lambda: 1.0,
            SimpleNamespace(), slam_args=options, lockfree_dedup=lockfree,
            enable_pointcloud_sampling=False)
        provider._deduplicate = lambda source, xyz, rgb, nrm: (xyz, rgb, nrm)

        def cloud(x, points):
            xyz = np.zeros((points, 3), dtype=np.float32)
            xyz[:, 0] = x
            provider._process_cloud(dict(count=points, xyz=xyz, rgb=np.zeros_like(xyz),
                                         normals=np.zeros_like(xyz), ts=float(x)))
            observer = provider._cloud_batch_observer
            if observer is not None:
                observer.finish_cloud()

        try:
            cloud(0, 100)
            assert len(model.get_xyz) == 100
            cloud(0, 100)
            cloud(2, 100)
            assert provider._pending_total == 200
            assert not model.attempt_sizes

            # Only the first 200 rows are admitted to the map by the cap.
            cloud(4, effective - 200)
            assert model.attempt_sizes == [effective]
            assert len(model.get_xyz) == 300
            assert provider._pending_total == 0

            # The next extend call reaches the map, but the map adds zero rows.
            cloud(8, effective)
            assert model.attempt_sizes == [effective, effective]
            assert len(model.get_xyz) == 300
            cloud(10, 100)
            provider._measurement_closed = lambda: 'r4_common_deadline'
            cloud(12, effective)
            assert provider._pending_total == 100
            assert model.attempt_sizes == [effective, effective]
        finally:
            provider.shutdown()

        path = Path(tmp) / 'cloud_batch_regions.json'
        if threshold is None:
            assert not path.exists()
            return
        evidence = json.loads(path.read_text())
        assert evidence['batch_min_points'] == effective
        assert evidence['terminal_pending_points'] == 100
        assert evidence['terminal_queue_size'] == 0
        assert evidence['bootstrap_cells'] == 1
        assert not evidence['overflow']
        assert evidence['counts']['write_attempts'] == 2
        assert evidence['counts']['positive_writes'] == 1
        assert evidence['counts']['zero_add_writes'] == 1
        assert evidence['counts']['added_points'] == 200
        regions = {(x, y, z): (first, insert) for x, y, z, first, insert in evidence['regions']}
        assert regions.keys() == {(1, 0, 0), (2, 0, 0), (4, 0, 0), (5, 0, 0)}
        first, insert = regions[(1, 0, 0)]
        assert 0 < first <= insert
        assert all(regions[cell][1] is None for cell in ((2, 0, 0), (4, 0, 0), (5, 0, 0)))
        batches = [dict(zip(evidence['batch_fields'], row)) for row in evidence['batches']]
        assert [batch['added_points'] for batch in batches] == [200, 0]
        assert batches[0]['first_candidate_mono_ns'] <= batches[0]['dispatch_mono_ns'] <= insert
        assert all((batch['commit_lock_wait_ns'] is not None) == lockfree for batch in batches)


if __name__ == '__main__':
    for lockfree in (False, True):
        for threshold in (None, 500, 1000):
            exercise(threshold, lockfree)
    for invalid in (0, -1, 1.5, True, '500'):
        try:
            PointCloudProvider(queue.Queue(), Model(), threading.RLock(), lambda: 1.0,
                               SimpleNamespace(), slam_args=SimpleNamespace(
                                   cloud_batch_min_points=invalid))
        except ValueError:
            continue
        raise AssertionError(f'invalid threshold accepted: {invalid!r}')
    print('Live cloud batch thresholds, region accounting, and deadline checks passed')
