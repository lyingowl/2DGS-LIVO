"""CPU-only counterexamples for RUN-END-A shutdown and RUN-END-B write contract.

Run with no CUDA device visibility:
    CUDA_VISIBLE_DEVICES="" python scripts/test_run_end.py

These checks prove the Python lifecycle protocol only.  They do not claim the
native SIGSEGV root cause (no native stack was available).
"""
import ast
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from utils.tmr_flow import FlowLedger, ShutdownIncomplete
from utils.tmr_boundary import R3Probe
from ros_bridge import SLAMDataBridge


class _Sub:
    def __init__(self):
        self.unregistered = 0

    def unregister(self):
        self.unregistered += 1


def _bridge(flow):
    bridge = SLAMDataBridge.__new__(SLAMDataBridge)
    bridge._flow = flow
    bridge._callback_cond = threading.Condition(threading.Lock())
    bridge._callbacks_active = 0
    bridge._accepting_callbacks = True
    bridge._late_callbacks = {}
    bridge._stop_lock = threading.Lock()
    bridge._stopped = False
    bridge._stop_timeout_sec = None
    bridge.img_sub = _Sub()
    bridge.odom_sub = _Sub()
    bridge.pc_sub = _Sub()
    return bridge


def _provider_stub():
    from scene import PointCloudProvider
    provider = PointCloudProvider.__new__(PointCloudProvider)
    provider._stop_event = threading.Event()
    return provider


def _wait_for(predicate, timeout=2.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(0.005)
    return False


def case_ledger_close_is_terminal():
    with tempfile.TemporaryDirectory() as tmp:
        flow = FlowLedger(tmp)
        flow.event('sentinel', 'occ-1')
        first = flow.close({})
        second = flow.close({})
        assert first is second, 'close must return the cached assessment'
        late = flow.event('post_close', 'occ-2')
        assert late['dropped'] is True and late['event_id'] is None
        assert flow.rejected_summary()['count'] == 1
        assert flow.rejected_summary()['by_stage'] == {'post_close': 1}
        lines = Path(tmp, 'events.jsonl').read_text().splitlines()
        assert len(lines) == 3, lines  # sentinel + summary + run_end
        assert all('post_close' not in line for line in lines)
        assert flow.closed is True


def case_inflight_callback_blocks_shutdown_and_late_callback_is_rejected():
    with tempfile.TemporaryDirectory() as tmp:
        flow = FlowLedger(tmp)
        bridge = _bridge(flow)
        entered, release, finished = (threading.Event(), threading.Event(),
                                      threading.Event())

        def in_flight():
            assert bridge._enter_callback('held') is True
            try:
                entered.set()
                release.wait(2.0)
                flow.event('inside_callback', 'occ-held')
            finally:
                bridge._leave_callback()
                finished.set()

        worker = threading.Thread(target=in_flight)
        worker.start()
        assert entered.wait(1.0)
        stopper_result = {}

        def stopper():
            stopper_result['stats'] = bridge.stop_accepting(timeout=2.0)

        stopper = threading.Thread(target=stopper)
        stopper.start()
        time.sleep(0.05)
        assert stopper.is_alive(), 'stop_accepting must wait for the held callback'
        assert bridge.img_sub.unregistered == 1
        release.set()
        worker.join(2.0)
        stopper.join(2.0)
        assert finished.is_set() and not stopper.is_alive()
        assert stopper_result['stats']['active'] == 0
        assert stopper_result['stats']['accepting'] is False

        before = len(flow.rows())
        assert bridge.pc_callback(object()) is None
        assert bridge.sync_callback(object(), object()) is None
        assert bridge._flow_receive('rgb', object()) is None
        assert len(flow.rows()) == before, 'late callbacks must not touch the ledger'
        stats = bridge.callback_stats()
        assert stats['late_total'] == 3, stats
        assert stats['late'] == {'pc_callback': 1, 'sync_callback': 1,
                                 'flow_receive_rgb': 1}
        # Close after the drain; a callback arriving after close is still gated
        # before it can reach the closed sqlite handle.
        flow.close({})
        assert bridge.pc_callback(object()) is None
        assert flow.rejected_summary()['count'] == 0
        assert bridge.callback_stats()['late_total'] == 4


def case_shutdown_timeout_and_idempotent_retry():
    with tempfile.TemporaryDirectory() as tmp:
        flow = FlowLedger(tmp)
        bridge = _bridge(flow)
        entered, release = threading.Event(), threading.Event()

        def held():
            assert bridge._enter_callback('held') is True
            try:
                entered.set()
                release.wait(2.0)
            finally:
                bridge._leave_callback()

        worker = threading.Thread(target=held)
        worker.start()
        assert entered.wait(1.0)
        try:
            bridge.stop_accepting(timeout=0.05)
            raise AssertionError('expected ShutdownIncomplete')
        except ShutdownIncomplete as exc:
            assert 'callback_drain_timeout' in str(exc)
        release.set()
        worker.join(2.0)
        stats = bridge.stop_accepting(timeout=1.0)
        assert stats['active'] == 0 and stats['stopped'] is True
        flow.close({})


def case_provider_join_timeout_and_normal_stop():
    provider = _provider_stub()
    started, release = threading.Event(), threading.Event()

    def stubborn():
        started.set()
        release.wait(2.0)

    provider._ingest_thread = threading.Thread(target=stubborn, daemon=True)
    provider._ingest_thread.start()
    assert started.wait(1.0)
    try:
        provider.stop_ingest(timeout=0.05)
        raise AssertionError('expected ShutdownIncomplete')
    except ShutdownIncomplete as exc:
        assert 'cloud_ingestion_did_not_stop' in str(exc)
    release.set()
    provider._ingest_thread.join(2.0)
    provider.stop_ingest(timeout=0.5)

    normal = _provider_stub()

    def exits_on_stop():
        normal._stop_event.wait(2.0)

    normal._ingest_thread = threading.Thread(target=exits_on_stop, daemon=True)
    normal._ingest_thread.start()
    assert _wait_for(lambda: normal._ingest_thread.is_alive())
    normal.stop_ingest(timeout=1.0)
    assert not normal._ingest_thread.is_alive()


class _Model:
    map_epoch = 7


def _probe(tmp):
    config = {
        'target_progress_sec': 140.0,
        'wall_budget_sec': 150.0,
        'scaling_modifier': 1.0,
        'terminal_snapshot': True,
        'frozen_train_md5s': [],
        'checkpoint_targets_sec': [140.0],
        'mapping': {},
    }
    probe = R3Probe(Path(tmp) / 'r3', config, _Model(), threading.RLock(),
                    None, None, [0])
    # The terminal contract is under test here; rendering is covered elsewhere.
    probe.batch = lambda *args, **kwargs: []
    return probe


def case_map_write_contract():
    with tempfile.TemporaryDirectory() as tmp:
        probe = _probe(tmp)
        try:
            probe.common_deadline_ns = time.monotonic_ns() + 5 * 10**9
            with probe.map_mutation('pointcloud_extend') as token:
                assert token['allowed'] is True
                assert token['submitted_after_deadline'] is False
            record = probe._map_mutations[-1]
            assert record['submitted_after_deadline'] is False
            assert record['crossed_deadline'] is False
            assert record['map_mutation_after_deadline'] is False

            # Submitted before the deadline, completed after it: contamination,
            # never a fake pass and never a timestamp rollback.
            with probe.map_mutation('pointcloud_extend') as token:
                probe.common_deadline_ns = time.monotonic_ns()
                time.sleep(0.002)
            crossed = probe._map_mutations[-1]
            assert token['allowed'] is True
            assert crossed['submitted_after_deadline'] is False
            assert crossed['crossed_deadline'] is True
            assert crossed['map_mutation_after_deadline'] is True

            # A request first made after the deadline is rejected before write.
            probe.common_deadline_ns = time.monotonic_ns() - 1
            before = len(probe._map_mutations)
            with probe.map_mutation('pointcloud_extend') as token:
                assert token['allowed'] is False
                assert token['submitted_after_deadline'] is True
            assert len(probe._map_mutations) == before
            assert len(probe._map_write_rejections) == 1
            assert probe.map_write_allowed() is False
            manifest = probe.capture_terminal([])
            assert manifest['map_mutation_after_deadline'] is True  # earlier crossing
            assert manifest['map_write_rejection_count'] == 1
            assert manifest['snapshot_epoch'] == 7
            again = probe.capture_terminal([])
            assert again == manifest, 'terminal capture must be idempotent'
            probe.events.flush()
            terminal_events = [json.loads(line) for line in
                               (Path(tmp) / 'r3' / 'events.jsonl').read_text().splitlines()]
            assert sum(e['event'] == 'terminal_watermark' for e in terminal_events) == 1
            assert sum(e['event'] == 'map_mutation_rejected' for e in terminal_events) == 1
        finally:
            probe.close()


def case_provider_rejects_post_deadline_write():
    os.environ.setdefault('TMR_TEST_CPU_ONLY', '1')
    with tempfile.TemporaryDirectory() as tmp:
        probe = _probe(tmp)
        try:
            probe.common_deadline_ns = time.monotonic_ns() - 1
            calls = {'bootstrap': 0, 'extend': 0, 'outcomes': []}

            class _G:
                _r3_probe = probe
                _r4_flow = None
                map_epoch = 7

                def get_xyz(self):
                    import torch
                    return torch.zeros((1, 3))

                def create_from_pcd(self, *args, **kwargs):
                    calls['bootstrap'] += 1

                def extend_xyz(self, *args, **kwargs):
                    calls['extend'] += 1

            from scene import PointCloudProvider
            provider = PointCloudProvider.__new__(PointCloudProvider)
            provider._r3_probe = probe
            provider.gaussians = _G()
            provider._lock = threading.RLock()
            provider._cameras_extent_fn = lambda: 1.0
            provider._opt = None
            provider._training_setup_args = None
            provider._min_new_points = 1
            provider._enable_online_extend = True
            provider._enable_pointcloud_sampling = False
            provider._use_vectorized_dedup = False
            provider._use_exact_vectorized_dedup = False
            provider._dynamic_voxel_filter = None
            provider._lock_profile = None
            provider._lockfree_dedup = False
            provider._initialized = False
            provider._pending_pcd_list = []
            provider._pending_total = 0
            provider._stats = dict(processed=0, skipped_tiny=0, sampled_empty=0,
                                   extend_disabled=0, loss_gate_skip=0)
            # Exercise the write-site token, not the earlier deadline guard.
            provider._measurement_closed = lambda: None
            cloud = dict(count=2, xyz=[[0, 0, 0], [1, 1, 1]],
                         rgb=[[1, 1, 1], [1, 1, 1]],
                         normals=[[0, 0, 0], [0, 0, 0]], ts=0.)
            provider._process_cloud_unchecked(cloud)
            assert calls['bootstrap'] == 0 and calls['extend'] == 0, calls
            assert provider._stats['processed'] == 0
        finally:
            probe.close()


def case_rejected_token_does_not_execute_body():
    """Reviewer run_end_b: rejected token must skip the body, not just log it."""
    with tempfile.TemporaryDirectory() as tmp:
        probe = _probe(tmp)
        try:
            probe.common_deadline_ns = time.monotonic_ns() + 10 * 10**9
            assert probe.map_write_allowed() is True
            probe.common_deadline_ns = time.monotonic_ns() - 1
            body_executed = False
            with probe.map_mutation('densify_and_prune') as token:
                if token is None or token.get('allowed', True):
                    body_executed = True
            assert token['allowed'] is False
            assert body_executed is False, 'rejected token must not run the map-write body'
            assert probe._map_mutations == []
            assert len(probe._map_write_rejections) == 1
            manifest = probe.capture_terminal([])
            assert manifest['map_mutation_after_deadline'] is False
            assert manifest['map_write_rejection_count'] == 1
            # Exact production shape: all three training-loop mutation sites
            # must bind the token and guard the body.
            source = (Path(__file__).resolve().parents[1] / 'train_slam.py').read_text()
            assert source.count('with _mutation_scope as _mutation_token:') == 3
            assert source.count("not _mutation_token.get('allowed', True)") == 3
            assert 'with _mutation_scope:' not in source
            tree = ast.parse(source)
            sites = []
            for node in ast.walk(tree):
                if not isinstance(node, ast.With):
                    continue
                if len(node.items) != 1:
                    continue
                target = node.items[0].optional_vars
                if isinstance(target, ast.Name) and target.id == '_mutation_token':
                    sites.append(node)
            assert len(sites) == 3, len(sites)
            for node in sites:
                assert len(node.body) == 1 and isinstance(node.body[0], ast.If)
                guard = node.body[0]
                assert "not _mutation_token.get('allowed', True)" in ast.unparse(guard.test)
                assert guard.orelse, 'guarded write body must be in the else branch' 
        finally:
            probe.close()


def main():
    cases = [
        case_ledger_close_is_terminal,
        case_inflight_callback_blocks_shutdown_and_late_callback_is_rejected,
        case_shutdown_timeout_and_idempotent_retry,
        case_provider_join_timeout_and_normal_stop,
        case_map_write_contract,
        case_provider_rejects_post_deadline_write,
        case_rejected_token_does_not_execute_body,
    ]
    results = {}
    for case in cases:
        case()
        results[case.__name__] = 'pass'
    print(json.dumps(dict(status='pass', cases=results), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
