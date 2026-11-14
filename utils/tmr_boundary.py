"""Opt-in R3 measurement primitives. Unknown provenance fails closed.

Targets advance explicitly 120 -> 150 after each completed batch. Pending
input stays owned by its Provider; this is not upstream transport accounting.
No image-quality decisions affect the frozen sample.
"""
import csv
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import threading
import time

from utils.render_snapshot import (RenderSnapshotSlot, render_inputs, state_digest,
                                   map_content_digest, DIGEST_PROTOCOL)
from utils.rgb_metrics import metric_record, METRIC_SCHEMA, METRIC_VERSION, MSE_FLOOR

SCHEMA = 'tmr-r3b-v1'
DOMAINS = ('train40', 'cal21', 'recent_holdout_10s', 'cumulative_holdout', 'hist60')
STOP_ON_SNAPSHOT_MISSING_ENV = 'TMR_STOP_ON_SNAPSHOT_MISSING'


def snapshot_stop_matches(reason, selector):
    """Opt-in stop selector; unset/0/false leaves production behavior unchanged."""
    if selector is None:
        return False
    value = str(selector).strip()
    if not value or value.lower() in ('0', 'false', 'off', 'no'):
        return False
    if value.lower() in ('1', 'true', 'yes', 'on'):
        return True
    return value in str(reason)


DEFAULT_R3_WALL_BUDGET_SEC = 150.0


def expected_r3_wall_budget_sec(config):
    """Expected R4-ready wall budget: explicit deadline or legacy 150 s.

    GS-Q1-R carries ``deadline_offset_sec`` in the R3 manifest whenever the
    training budget is explicit.  The R3 wall budget and the R4 guards must use
    that same value; otherwise the probe would freeze at ready+150 before a
    160 s deadline.  Manifests without the field keep the old 150 s contract.
    """
    value = config.get('deadline_offset_sec', DEFAULT_R3_WALL_BUDGET_SEC)
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError('deadline_offset_sec must be numeric')
    if not math.isfinite(value) or value <= 0:
        raise ValueError('deadline_offset_sec must be finite and positive')
    return value


def validate_target_schedule(targets):
    """Validate an explicit checkpoint-target schedule.

    The R3 target is no longer a fixed ``[120]``/``[150]``/``[120,150]``
    whitelist: any non-empty, finite, strictly increasing list of positive bag
    seconds is accepted, so new schedules such as ``[120,140]`` can run without
    code changes.  The legacy defaults remain valid (they satisfy the rule).
    """
    try:
        values = [float(value) for value in targets]
    except (TypeError, ValueError):
        raise ValueError('targets must be a sequence of finite positive numbers')
    if not values:
        raise ValueError('target schedule must be non-empty')
    for value in values:
        if not math.isfinite(value) or value <= 0:
            raise ValueError('targets must be finite and positive: %r' % (value,))
    for previous, current in zip(values, values[1:]):
        if current <= previous:
            raise ValueError('targets must be strictly increasing: %r -> %r' % (previous, current))
    return values


def metric_invalid_reasons(row, expected_md5=None):
    """Validate R0 sufficient statistics before a score can count as measured."""
    if row is None:
        return ['missing_metric']
    reasons=[]
    if row.get('valid') is not True:
        reasons.append('valid_not_true')
    if row.get('metric_schema') != METRIC_SCHEMA or row.get('metric_version') != METRIC_VERSION:
        reasons.append('unsupported_metric_contract')
    n=row.get('n_elements')
    if type(n) is not int or n <= 0 or n % 3:
        reasons.append('invalid_n_elements')
    values={}
    for name in ('sse_rgb','mse_rgb','psnr'):
        try:
            values[name]=float(row[name])
            if not math.isfinite(values[name]):
                raise ValueError()
        except (KeyError,TypeError,ValueError,OverflowError):
            reasons.append('nonfinite_or_missing_'+name)
    if len(values)==3 and all(math.isfinite(v) for v in values.values()):
        if values['sse_rgb'] < 0 or values['mse_rgb'] < 0:
            reasons.append('negative_error_statistics')
        elif type(n) is int and n > 0:
            if not math.isclose(values['mse_rgb'],values['sse_rgb']/n,rel_tol=1e-9,abs_tol=1e-12):
                reasons.append('mse_sse_count_mismatch')
            expected=-10.*math.log10(max(values['mse_rgb'],MSE_FLOOR))
            if not math.isclose(values['psnr'],expected,rel_tol=0.,abs_tol=1e-6):
                reasons.append('psnr_statistics_mismatch')
    if expected_md5 is not None and row.get('image_md5') != expected_md5:
        reasons.append('metric_identity_mismatch')
    if not row.get('mask_hash') or not row.get('eval_event_id'):
        reasons.append('missing_metric_provenance')
    if row.get('measurement_status','measured') != 'measured':
        reasons.append('invalid_measurement_status')
    return reasons


def _json_safe(value):
    # Machine JSON uses null for nonfinite diagnostics; reasons retain why.
    if isinstance(value,float) and not math.isfinite(value):
        return None
    if isinstance(value,dict):
        return {k:_json_safe(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):
        return [_json_safe(v) for v in value]
    return value


def _triplet_reasons(record, final_row, md5):
    reasons={}
    for phase,rows in (('first',record.get('first',[])),('exit',record.get('exit',[])),
                       ('final',[] if final_row is None else [final_row])):
        errors=metric_invalid_reasons(rows[0],md5) if len(rows)==1 else ['missing_or_duplicate_metric']
        if errors:
            reasons[phase]=errors
    return reasons


def hash_sample(md5s, n=40):
    values = list(md5s)
    if len(values) != len(set(values)):
        raise ValueError('ambiguous/duplicate frozen MD5 identity')
    return sorted(values, key=lambda m: hashlib.sha256(('tmr-probe-v1:' + m).encode()).hexdigest())[:n]


def provenance_of(value):
    """Never infer constituent source times from a package tail/header/mean."""
    raw = value.get('input_provenance') if isinstance(value, dict) else getattr(value, 'input_provenance', None)
    if isinstance(raw, (str, bytes)):
        raw = json.loads(raw)
    # numpy scalar strings are read without requiring pickle in replay files.
    if hasattr(raw, 'item'):
        raw = raw.item()
        if isinstance(raw, str):
            raw = json.loads(raw)
    return raw if isinstance(raw, dict) else None


class BoundaryLedger:
    """Disk-backed observed input index. Not a substitute for upstream R4 events."""
    def __init__(self, directory, mapping, target_progress_sec):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.mapping = deepcopy(mapping)
        self.target = float(target_progress_sec)
        if not math.isfinite(self.target) or self.target <= 0:
            raise ValueError('R3 quality target must be a finite positive bag time')
        self.origin = self.mapping.get('publication_origin_sec')
        self.offsets = self.mapping.get('topic_offsets_sec', {})
        # ``strict`` keeps the original constituent-time contract.  ``bag_record``
        # is the explicit record-level diagnostic scope: only the frozen bag
        # origin/hash/run and the record order/level are treated as known, while
        # the message-internal RGB/geometry composition stays unknown.
        self.scope = str(self.mapping.get('scope', 'strict') or 'strict')
        if self.scope not in ('strict', 'bag_record'):
            raise ValueError('unknown provenance scope %r' % (self.scope,))
        self.bag_run_id = self.mapping.get('bag_run_id')
        self.bag_sha256 = self.mapping.get('bag_sha256')
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(self.directory / 'inputs.sqlite3'), check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS inputs '
                        '(seq INTEGER PRIMARY KEY, topic TEXT, input_id TEXT, status TEXT, payload TEXT)')
        if self.db.execute('SELECT COUNT(*) FROM inputs').fetchone()[0]:
            raise FileExistsError('nonempty R3 input ledger')
        self.seq = 0
        self.cloud_ingest_seq = self.rgb_update_seq = 0
        self.cloud_source_time_max = None
        self.progress_max = None
        self.observed_progress_max = None
        self.source_unknown = False
        self.unknown = False
        # Compact identity->split registry so the ledger can enforce train/test
        # isolation without owning camera objects.
        self._identities = {}

    def classify(self, topic, value):
        provenance = provenance_of(value)
        if self.scope == 'bag_record':
            return self._classify_bag_record(topic, provenance)
        if self.origin is None or topic not in self.offsets or not provenance:
            return dict(status='unknown', progress=None, source_max=None,
                        input_id=None if not provenance else provenance.get('input_id'),
                        reason='missing frozen publication mapping or constituent provenance')
        parts = provenance.get('components')
        if not isinstance(parts, list) or not parts or not provenance.get('input_id'):
            return dict(status='unknown', progress=None, source_max=None,
                        input_id=provenance.get('input_id'), reason='missing constituent provenance')
        try:
            publication = [float(p['publication_time']) + float(self.offsets[topic]) - float(self.origin) for p in parts]
            if not all(math.isfinite(t) for t in publication):
                raise ValueError('nonfinite publication time')
        except (KeyError, ValueError, TypeError):
            return dict(status='unknown', progress=None, source_max=None,
                        input_id=provenance.get('input_id'), reason='unknown constituent publication time')
        source = [p.get('source_time') for p in parts]
        known_source = all(isinstance(t, (int, float)) and math.isfinite(t) for t in source)
        # A source timestamp is reported, never fabricated from publication.
        return dict(status='future' if max(publication) > self.target else 'admitted',
                    progress=max(publication), source_max=max(source) if known_source else None,
                    input_id=provenance['input_id'], source_known=known_source,
                    reason='' if known_source else 'publication boundary only; source time unknown')

    def _classify_bag_record(self, topic, provenance):
        """Record-level only: origin/hash/run/record order are verifiable.

        The publication time is the bag record time shifted by the frozen topic
        mapping.  The internal source composition is deliberately *not* inferred
        from the package, so ``source_max`` stays ``None`` and the strict
        constituent contract is never claimed.
        """
        reason = 'record-level bag boundary only; message-internal source composition unknown'
        if self.origin is None or topic not in self.offsets:
            return dict(status='unknown', progress=None, source_max=None, input_id=None,
                        reason='missing frozen bag origin/topic mapping', provenance_scope=self.scope)
        if not provenance or not provenance.get('input_id'):
            return dict(status='unknown', progress=None, source_max=None, input_id=None,
                        reason='missing bag record provenance', provenance_scope=self.scope)
        if self.bag_run_id is not None and provenance.get('bag_run_id') not in (None, self.bag_run_id):
            return dict(status='unknown', progress=None, source_max=None,
                        input_id=provenance.get('input_id'),
                        reason='bag run id mismatch', provenance_scope=self.scope)
        if self.bag_sha256 is not None and provenance.get('bag_sha256') not in (None, self.bag_sha256):
            return dict(status='unknown', progress=None, source_max=None,
                        input_id=provenance.get('input_id'),
                        reason='bag sha256 mismatch', provenance_scope=self.scope)
        raw = provenance.get('bag_progress_sec')
        if raw is not None:
            try:
                progress = float(raw) + float(self.offsets[topic])
            except (TypeError, ValueError):
                progress = None
        else:
            parts = provenance.get('components')
            if not isinstance(parts, list) or not parts:
                progress = None
            else:
                try:
                    progress = max(float(p['publication_time']) + float(self.offsets[topic])
                                   - float(self.origin) for p in parts)
                except (KeyError, TypeError, ValueError):
                    progress = None
        if progress is None or not math.isfinite(progress):
            return dict(status='unknown', progress=None, source_max=None,
                        input_id=provenance.get('input_id'), reason=reason,
                        provenance_scope=self.scope)
        return dict(status='future' if progress > self.target else 'admitted',
                    progress=progress, source_max=None,
                    input_id=provenance['input_id'], source_known=False,
                    bag_record_index=provenance.get('bag_record_index'),
                    reason=reason, provenance_scope=self.scope)

    def admit(self, topic, value):
        row = self.classify(topic, value)
        with self.lock:
            self.seq += 1
            if row['progress'] is not None:
                self.observed_progress_max = max(self.observed_progress_max if self.observed_progress_max is not None else -math.inf, row['progress'])
            if row['status'] == 'unknown':
                self.unknown = True
            if row['status'] == 'admitted':
                self.progress_max = max(self.progress_max if self.progress_max is not None else -math.inf, row['progress'])
                self.source_unknown |= not row['source_known']
                if topic == 'cloud':
                    self.cloud_ingest_seq += 1
                    if row['source_max'] is not None:
                        self.cloud_source_time_max = max(self.cloud_source_time_max if self.cloud_source_time_max is not None else -math.inf, row['source_max'])
            self.db.execute('INSERT INTO inputs VALUES(?,?,?,?,?)',
                            (self.seq, topic, row['input_id'], row['status'], json.dumps(row)))
            self.db.commit()
        return row['status'] == 'admitted'

    def defer(self, topic, value):
        row = self.classify(topic, value)
        if row['status'] != 'future':
            raise ValueError('only proven future input can be pending')
        row['status'] = 'pending'
        with self.lock:
            last = self.db.execute('SELECT status FROM inputs WHERE topic=? AND input_id=? ORDER BY seq DESC LIMIT 1',
                                   (topic,row['input_id'])).fetchone()
            if last is not None and last[0] == 'pending':
                return
            self.seq += 1
            self.observed_progress_max = max(self.observed_progress_max if self.observed_progress_max is not None else -math.inf, row['progress'])
            self.db.execute('INSERT INTO inputs VALUES(?,?,?,?,?)',
                            (self.seq,topic,row['input_id'],'pending',json.dumps(row)))
            self.db.commit()

    def discard_pending(self, topic, value, reason):
        row=self.classify(topic,value)
        row.update(status='discarded',reason=str(reason))
        with self.lock:
            self.seq += 1
            self.db.execute('INSERT INTO inputs VALUES(?,?,?,?,?)',
                            (self.seq,topic,row['input_id'],'discarded',json.dumps(row)))
            self.db.commit()

    def note_identity(self, key, split):
        """Register an accepted occurrence so test frames can never be trained."""
        self._identities[(int(key[0]), key[1])] = str(split)

    def note_rgb_update(self, cam):
        row = self.classify('rgb', cam)
        if row['status'] != 'admitted':
            raise ValueError('RGB optimizer update exceeds/has unknown information boundary')
        split = self._identities.get((int(getattr(cam, 'frame_uid', cam.uid)), cam.image_md5))
        if split is None:
            split = getattr(cam, 'split', None)
        if split == 'test':
            raise ValueError('test-split frame received an optimizer update; train/test isolation is broken')
        self.rgb_update_seq += 1

    def summary(self):
        with self.lock:
            counts, digest = {}, hashlib.sha256()
            for topic, input_id, status, payload in self.db.execute('SELECT topic,input_id,status,payload FROM inputs ORDER BY seq'):
                key = topic + ':' + status
                counts[key] = counts.get(key, 0) + 1
                digest.update(json.dumps([topic, input_id, status, json.loads(payload)], sort_keys=True).encode())
            pending = dict(rgb=0,cloud=0)
            for topic, status in self.db.execute('SELECT a.topic,a.status FROM inputs a WHERE a.seq=(SELECT MAX(b.seq) FROM inputs b WHERE b.topic=a.topic AND b.input_id=a.input_id)'):
                if status == 'pending':
                    pending[topic] += 1
            return dict(target_progress_sec=self.target, counts=counts, counts_semantics='cumulative input transitions; pending_observed is the current unresolved set', input_index_sha256=digest.hexdigest(),
                        pending_observed=pending,
                        consumed_before_target={topic: counts.get(topic+':admitted',0) for topic in ('rgb','cloud')},
                        rejected_observed={topic: counts.get(topic+':future',0)+counts.get(topic+':unknown',0)+counts.get(topic+':discarded',0) for topic in ('rgb','cloud')},
                        pending_before_target='unknown: upstream queue not indexed',
                        bag_mapping_sha256=hashlib.sha256(json.dumps(self.mapping, sort_keys=True).encode()).hexdigest(),
                        accounting_scope='Provider observed only; upstream/drop/pending totals unknown',
                        bag_progress_sec=self.observed_progress_max, consumed_progress_max=self.progress_max, cloud_ingest_seq=self.cloud_ingest_seq,
                        cloud_source_time_max=self.cloud_source_time_max, rgb_update_seq=self.rgb_update_seq,
                        boundary_status='unknown' if self.unknown else 'publication_progress_only' if self.source_unknown else 'constituent_times_available',
                        provenance_scope=self.scope,
                        strict_sensor_boundary=('unverified: record-level bag boundary only; message-internal composition unknown'
                                                if self.scope == 'bag_record'
                                                else 'unverified: publication/source causal mapping not established'))

    def close(self):
        self.db.close()


class R3Probe:
    """Synchronous diagnostic consumer; no queued map copies, default OFF.

    Provider and optimizer must hold map_lock before callback. A capture lease
    covers reconstruction, all consumers and deletion of CPU/GPU references.
    This deliberately costs a synchronous render at first/exit.
    """
    def __init__(self, directory, config, model, map_lock, pipe, background,
                 iteration_ref, *, evaluate=None):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.config = deepcopy(config)
        if config.get('scaling_modifier', 1.) != 1.:
            raise ValueError('R3 diagnostic supports scaling_modifier=1.0 only')
        self.model, self.map_lock, self.pipe, self.background = model, map_lock, pipe, background
        # D4_LOCK: camera admission metadata has its own short lock.  Camera
        # accept never waits for the Gaussian writer map_lock; terminal code
        # acquires map_lock first, then this lock, for a consistent order.
        self.accept_lock = threading.RLock()
        self.before_terminal = None
        self.iteration_ref = iteration_ref
        self.targets = validate_target_schedule(
            config.get('checkpoint_targets_sec', [config['target_progress_sec']]))
        self.target_index = 0
        self.pending_topics = set()
        self.ledger = BoundaryLedger(self.directory, config.get('mapping', {}), self.targets[0])
        self.train_md5s = hash_sample(config['frozen_train_md5s'])
        self.expected_train40 = int(config.get('expected_train40', 40))
        self.domains = {'train40': self.train_md5s, 'cal21': list(config.get('cal21_md5s', [])),
                        'hist60': list(config.get('hist60_md5s', [])),
                        'holdout': list(config.get('frozen_holdout_md5s', []))}
        hist60_app = config.get('hist60_split_applicability') or {}
        self.hist60_split_applicability = dict(
            train=(None if hist60_app.get('train') is None else int(hist60_app['train'])),
            test=(None if hist60_app.get('test') is None else int(hist60_app['test'])))
        from utils.camera_history import CameraHistory
        self.history = CameraHistory(self.directory / 'cameras', include_depth=False)
        self.seq = 0
        self.events = open(self.directory / 'events.jsonl', 'x')
        self.measurements = open(self.directory / 'measurements.jsonl', 'x')
        self.attempts = open(self.directory / 'measurement_attempts.jsonl', 'x')
        self._last_batch_attempts = []
        self.evaluate = evaluate or self._evaluate
        self.slot = RenderSnapshotSlot()
        self.frozen = False
        self.stop_on_snapshot_missing = os.environ.get(STOP_ON_SNAPSHOT_MISSING_ENV, '')
        self._snapshot_stop_requested = False
        self.started_monotonic_ns = time.monotonic_ns()
        self.wall_budget_sec = float(config.get('wall_budget_sec',150.))
        if not math.isfinite(self.wall_budget_sec) or self.wall_budget_sec <= 0:
            raise ValueError('wall_budget_sec must be positive')
        # PF1 common-budget anchor: set from the release plan at ready.  Until
        # then the legacy 150s diagnostic wall budget remains the only stop.
        self.common_deadline_ns = None
        self.hard_limit_ns = None
        self.common_target_sec = None
        self.first_remaining_progress_sec = None
        self.deadline_reason = None
        model._r3_write_allowed = lambda: not self.frozen
        self._seen = {}  # Only frozen measured identities (at most 40+21+60+holdout).
        self._train_records = {}
        self._md5_occurrence = {}
        self._ambiguous_md5 = set()
        self._closed = False
        # M2V1: an independent terminal state is opt-in for new manifests.  It
        # never advances target_index and is stored outside checkpoint_<target>.
        self.terminal_enabled = bool(config.get('terminal_snapshot', False))
        self._terminal = None
        self._terminal_state = None
        self._terminal_missing = None
        self._terminal_deadline_detected_ns = None
        self._gpu_completions = []
        self._map_mutations = []
        self._map_write_rejections = []
        self._map_mutation_after_deadline = False
        self._map_mutation_failed = False
        self._map_mutation_failures = []
        self.stop_gate = None
        self._ingest_alive_fn = None
        self.manifest = dict(schema=SCHEMA, config=config, train40=self.train_md5s,
                             train_sample_rule="SHA256('tmr-probe-v1:'+MD5) ascending, first 40; no replacement",
                             expected_counts=dict(train40=self.expected_train40, cal21=21, hist60=60),
                             diagnostic_start_monotonic_ns=self.started_monotonic_ns, wall_budget_sec=self.wall_budget_sec,
                             wall_budget_semantics='diagnostic construction budget; not R4 ready+5/145 measurement window',
                             checkpoint_mode='explicit serial target schedule', checkpoint_targets_sec=self.targets, checkpoints=[],
                             limitations=['full ROS and replay eager transport mapping not validated',
                                          'no upstream bag/drop/pending accounting; Provider observed ledger only',
                                          'source-publication causal mapping unverified',
                                          'full ROS/training cost not validated'])
        self._write_manifest()

    def _offer_locked(self, topic, value):
        if self.frozen:
            if self.ledger.classify(topic,value)['status'] == 'future':
                self.ledger.defer(topic,value)
            return False
        row = self.ledger.classify(topic,value)
        if row['status'] == 'future':
            self.ledger.defer(topic,value)
            self.pending_topics.add(topic)
            return False
        if self.ledger.admit(topic,value):
            self.pending_topics.discard(topic)
            return True
        return False

    def offer(self, topic, value):
        """Cloud/map offer path; retains the Gaussian writer lock.

        Camera offers must use ``offer_camera`` and never take map_lock.
        """
        with self.map_lock:
            return self._offer_locked(topic, value)

    def offer_camera(self, value):
        """Camera admission metadata only; never waits for Gaussian map_lock."""
        with self.accept_lock:
            return self._offer_locked('rgb', value)

    def bind_common_deadline(self, ready_ns, first_remaining_progress_sec, *,
                             target_progress_sec=140.0, rate=1.0, hard_limit_sec=150.0,
                             release_plan=None, deadline_offset_sec=None):
        """Pin the OFF/ON-shared optimization deadline to the PF1 release anchor.

        Default: ``deadline = ready + (target - first_remaining_progress)/rate``.
        An explicit ``deadline_offset_sec`` (GS-Q1-R opt-in) pins the budget to
        ``ready + offset`` while keeping the same target/first provenance.  The
        anchor is the exact first released bag record; the prefix end is never
        used as a substitute.  The wall hard limit remains an abnormal-exit
        guard and never extends the optimization budget.
        """
        ready_ns = int(ready_ns)
        first = float(first_remaining_progress_sec)
        if not math.isfinite(first):
            raise ValueError('first_remaining_progress_sec must be finite')
        rate = float(rate)
        target = float(target_progress_sec)
        hard = float(hard_limit_sec)
        if rate <= 0 or target <= 0 or hard <= 0:
            raise ValueError('rate/target/hard limit must be positive')
        if deadline_offset_sec is None:
            offset = (target - first) / rate
            definition = 'ready + (target - first_remaining_progress)/rate'
        else:
            offset = float(deadline_offset_sec)
            if not math.isfinite(offset) or offset <= 0:
                raise ValueError('deadline_offset_sec must be finite and positive')
            definition = 'ready + deadline_offset_sec (explicit budget)'
        if hard + 1e-9 < offset:
            raise ValueError('hard limit is earlier than the common deadline')
        self.ready_monotonic_ns = ready_ns
        self.common_target_sec = target
        self.first_remaining_progress_sec = first
        self.common_deadline_ns = ready_ns + int(round(offset * 1e9))
        self.hard_limit_ns = ready_ns + int(round(hard * 1e9))
        self.manifest.update(
            common_deadline_monotonic_ns=self.common_deadline_ns,
            common_deadline_definition=definition,
            common_target_progress_sec=target, first_remaining_progress_sec=first,
            hard_limit_monotonic_ns=self.hard_limit_ns, release_plan=release_plan,
            wall_budget_semantics='PF1 common optimization deadline; 150s hard exit is not an optimization budget')
        self._write_manifest()

    def _note_snapshot_missing_stop(self, reason):
        """Opt-in: freeze/stop after a matching snapshot_missing event.

        Default environment is empty, so normal training and the old M2V runs
        keep the pre-existing deadline-only behavior.  The stop is observed by
        the training loop at its next guard; no process is killed externally.
        """
        if self._snapshot_stop_requested:
            return False
        if not snapshot_stop_matches(reason, self.stop_on_snapshot_missing):
            return False
        self._snapshot_stop_requested = True
        self.frozen = True
        self.manifest['stop_status'] = 'diagnostic_stop: %s' % reason
        self.manifest['diagnostic_stop_reason'] = str(reason)
        self._event('measurement_stopped', reason=self.manifest['stop_status'])
        self._write_manifest()
        return True

    def stop_requested(self):
        """True once the shared deadline, hard limit, or opt-in stop matched."""
        if self._snapshot_stop_requested or self.frozen:
            return True
        now = time.monotonic_ns()
        if self.common_deadline_ns is not None and now >= self.common_deadline_ns:
            return True
        if self.hard_limit_ns is not None and now >= self.hard_limit_ns:
            return True
        return False

    def set_ingest_alive(self, predicate):
        """Register a provider-liveness probe; terminal is never suppressed by it."""
        self._ingest_alive_fn = predicate

    def _hist60_applicability(self):
        """Frozen total stays 60; the contract counts train-applicable rows only."""
        train = self.hist60_split_applicability.get('train')
        test = self.hist60_split_applicability.get('test')
        return dict(
            frozen_total=len(self.domains.get('hist60', [])),
            split_applicability=dict(train=train, test=test),
            n_train=train, n_test=test,
            required_for_contract=train,
            denominator_semantics=('frozen identity total retained; contract requires '
                                   'train-applicable identities (test rows are holdout only)'))

    def note_gpu_completion(self, cam, *, iteration=None, receipt=None,
                            completion_ns=None, completion_evidence='torch_cuda_synchronize'):
        """Explicit R3-only completion mapping at the post-step CUDA synchronize.

        R4 has its own ``optimizer_completed`` receipt in a separate ledger.  This
        event makes the R3 terminal boundary comparable without pretending it is
        the R4 event, and marks completions at/after the shared deadline as
        out-of-bounds rather than counting them in the window.
        """
        if not self.terminal_enabled:
            return None
        completion_ns = int(completion_ns if completion_ns is not None else time.monotonic_ns())
        deadline = self.common_deadline_ns
        in_window = deadline is None or completion_ns < int(deadline)
        step_index = getattr(self.model, '_r3_optimizer_step_index', None)
        row = self._event(
            'optimizer_completed', cam,
            completion_evidence=completion_evidence,
            completion_monotonic_ns=completion_ns,
            in_window=in_window,
            out_of_bounds=(None if deadline is None else not in_window),
            common_deadline_monotonic_ns=deadline,
            iteration=int(iteration if iteration is not None else self.iteration_ref[0]),
            step_index=step_index,
            step_token=(None if receipt is None else getattr(receipt, 'token', None)),
            rgb_update_seq=self.ledger.rgb_update_seq,
            map_epoch=int(self.model.map_epoch))
        self._gpu_completions.append(dict(
            event_seq=row['event_seq'], frame_uid=row.get('frame_uid'),
            image_md5=row.get('image_md5'), completion_monotonic_ns=completion_ns,
            in_window=in_window, step_index=step_index,
            step_token=row.get('step_token'), rgb_update_seq=row['rgb_update_seq'],
            iteration=row['iteration'], map_epoch=row['map_epoch'],
            completion_evidence=completion_evidence))
        return row

    def map_write_allowed(self):
        """Submission gate used by training-loop mutation sites.

        A write that already started before the deadline is not rolled back;
        ``end_map_mutation`` still records the crossing as contamination.
        The opt-in stop gate is stricter than D: after C no *new* map
        operation may be admitted.  An already admitted context may finish.
        """
        gate = self.stop_gate
        if gate is not None and getattr(gate, 'enabled', False):
            if not gate.bound:
                # Only pointcloud_bootstrap has the explicit pre-bound domain;
                # non-bootstrap writers must not slip through before D is bound.
                return False
            if gate.state_at() != 'OPEN':
                return False
        deadline = self.common_deadline_ns
        return deadline is None or time.monotonic_ns() < int(deadline)

    def begin_map_mutation(self, kind):
        """Open a map-write interval before the actual densify/reset call.

        RUN-END-B: the submission instant is checked against the shared
        deadline.  A request first made at/after the deadline is rejected and
        never enters the mutation ledger as a write.  A request that started
        before the deadline remains eligible to cross it and is recorded as
        contaminated at completion.
        """
        if not self.terminal_enabled:
            return None
        submit_ns = time.monotonic_ns()
        deadline = self.common_deadline_ns
        submitted_after = deadline is not None and submit_ns >= int(deadline)
        token = dict(kind=str(kind), start_monotonic_ns=submit_ns,
                     submit_monotonic_ns=submit_ns,
                     map_epoch_before=int(self.model.map_epoch),
                     iteration=int(self.iteration_ref[0]),
                     submitted_after_deadline=submitted_after,
                     allowed=not submitted_after)
        if submitted_after:
            rejection = dict(kind=str(kind), submit_monotonic_ns=submit_ns,
                             common_deadline_monotonic_ns=deadline,
                             map_epoch=int(self.model.map_epoch),
                             iteration=int(self.iteration_ref[0]),
                             reason='submitted_after_common_deadline')
            self._map_write_rejections.append(rejection)
            self._event('map_mutation_rejected', kind=str(kind),
                        submit_monotonic_ns=submit_ns,
                        common_deadline_monotonic_ns=deadline,
                        map_epoch=int(self.model.map_epoch),
                        reason=rejection['reason'])
        return token

    def end_map_mutation(self, token, *, completion_ns=None, success=True,
                         sync_ok=True, error=None):
        """Close the interval after the write is observable (caller may sync)."""
        if token is None or not token.get('allowed', True):
            return None
        completion_ns = int(completion_ns if completion_ns is not None
                            else time.monotonic_ns())
        deadline = self.common_deadline_ns
        in_window = deadline is None or completion_ns < int(deadline)
        after_deadline = deadline is not None and not in_window
        crossed = bool(token.get('submit_monotonic_ns') is not None
                       and token.get('submit_monotonic_ns') < int(deadline)
                       and after_deadline) if deadline is not None else False
        if after_deadline:
            self._map_mutation_after_deadline = True
        failure = None
        if not success:
            failure = 'body_exception'
        elif not sync_ok:
            failure = 'cuda_sync_failed'
        if failure is not None:
            self._map_mutation_failed = True
            self._map_mutation_failures.append(dict(
                kind=token['kind'], submit_monotonic_ns=token.get(
                    'submit_monotonic_ns', token['start_monotonic_ns']),
                completion_monotonic_ns=completion_ns,
                reason=failure, error=None if error is None else str(error),
                iteration=token['iteration']))
        row = self._event(
            'map_mutation', kind=token['kind'],
            start_monotonic_ns=token['start_monotonic_ns'],
            submit_monotonic_ns=token.get('submit_monotonic_ns', token['start_monotonic_ns']),
            completion_monotonic_ns=completion_ns,
            common_deadline_monotonic_ns=deadline,
            in_window=in_window,
            submitted_after_deadline=False,
            crossed_deadline=crossed,
            map_mutation_after_deadline=after_deadline,
            success=bool(success and sync_ok),
            sync_ok=bool(sync_ok),
            failure_reason=failure,
            mutation_error=None if error is None else str(error),
            map_epoch_before=token['map_epoch_before'],
            map_epoch_after=int(self.model.map_epoch),
            iteration=token['iteration'])
        record = dict(event_seq=row['event_seq'], kind=token['kind'],
                      start_monotonic_ns=token['start_monotonic_ns'],
                      submit_monotonic_ns=token.get('submit_monotonic_ns', token['start_monotonic_ns']),
                      completion_monotonic_ns=completion_ns,
                      common_deadline_monotonic_ns=deadline,
                      in_window=in_window,
                      submitted_after_deadline=False,
                      crossed_deadline=crossed,
                      map_mutation_after_deadline=after_deadline,
                      success=bool(success and sync_ok),
                      sync_ok=bool(sync_ok),
                      failure_reason=failure,
                      mutation_error=None if error is None else str(error),
                      map_epoch_before=token['map_epoch_before'],
                      map_epoch_after=int(self.model.map_epoch),
                      iteration=token['iteration'])
        self._map_mutations.append(record)
        return record

    @contextmanager
    def map_mutation(self, kind):
        """Shared main-loop guard: record start/end and synchronize before end.

        Contract: callers MUST check ``token['allowed']`` and skip the body when
        it is false.  This context manager cannot suppress the body by itself.
        """
        gate = self.stop_gate
        gate_token = None
        gate_state = None
        if gate is not None and getattr(gate, 'enabled', False):
            # ready 前只有 bootstrap 初始化域可绕过 bound；extend/densify/
            # reset 等非 bootstrap 写必须在 D 绑定后由 C/D 控制。
            decision = gate.try_begin(
                kind, allow_unbound=(str(kind) == 'pointcloud_bootstrap'))
            if not decision.allowed:
                yield dict(allowed=False, gate_state=decision.state,
                           gate_reason=decision.reason,
                           start_monotonic_ns=time.monotonic_ns(),
                           submit_monotonic_ns=time.monotonic_ns())
                return
            gate_token, gate_state = decision.token, decision.state
        token = self.begin_map_mutation(kind)
        if token is not None and not token.get('allowed', True):
            if gate_token is not None:
                gate.abort(gate_token, reason='r3_map_mutation_rejected')
            yield token
            return
        success = False
        sync_ok = True
        error = None
        try:
            yield token
            success = True
        except BaseException as exc:
            error = exc
            raise
        finally:
            if token is not None:
                try:
                    import torch
                    if torch.cuda.is_available():
                        torch.cuda.synchronize()
                except BaseException as exc:
                    sync_ok = False
                    error = exc
                self.end_map_mutation(token, success=success,
                                      sync_ok=sync_ok, error=error)
            if gate_token is not None:
                gate.complete(
                    gate_token, success=success and sync_ok,
                    evidence=('r3_map_mutation_cuda_sync'
                              if sync_ok else 'r3_map_mutation_sync_failed'),
                    error=error)

    def note_terminal_missing(self, reason, *, deadline_known=None,
                              deadline_reached=None, ingest_alive=None):
        """Record a non-successful terminal once; never write terminal/manifest."""
        with self.map_lock:
            if self._terminal is not None or not self.terminal_enabled:
                return None
            if self._closed:
                return None
            if self._terminal_missing is not None:
                return dict(self._terminal_missing)
            now = time.monotonic_ns()
            deadline = self.common_deadline_ns
            if deadline_known is None:
                deadline_known = deadline is not None
            if deadline_reached is None:
                deadline_reached = bool(deadline is not None and now >= int(deadline))
            if callable(self._ingest_alive_fn):
                try:
                    ingest_alive = bool(self._ingest_alive_fn())
                except Exception:
                    ingest_alive = None
            boundary = self.ledger.summary()
            record = dict(
                schema='tmr-terminal-missing-v1', kind='terminal_missing',
                phase='terminal', reason=str(reason),
                deadline_known=bool(deadline_known),
                deadline_reached=bool(deadline_reached),
                common_deadline_monotonic_ns=deadline,
                capture_monotonic_ns=now,
                terminal_manifest_written=False,
                receipt_count=len(self._gpu_completions),
                admitted_progress_max=boundary.get('consumed_progress_max'),
                observed_progress_max=boundary.get('observed_progress_max',
                                                   boundary.get('bag_progress_sec')),
                pending_observed=boundary.get('pending_observed'),
                map_epoch=int(self.model.map_epoch),
                iteration=int(self.iteration_ref[0]),
                ingest_alive=ingest_alive)
            (self.directory / 'terminal_missing.json').write_text(
                json.dumps(_json_safe(record), indent=2, sort_keys=True,
                           allow_nan=False) + '\n')
            self.manifest['terminal_missing'] = record
            self._event('terminal_missing', reason=str(reason),
                        deadline_known=bool(deadline_known),
                        deadline_reached=bool(deadline_reached),
                        common_deadline_monotonic_ns=deadline,
                        receipt_count=len(self._gpu_completions))
            self._write_manifest()
            self._terminal_missing = record
            return dict(record)

    def _receipt_validation(self, receipts):
        if not receipts:
            return 'missing', ['no_completion_receipt']
        invalid = []
        required = ('completion_monotonic_ns', 'completion_evidence',
                    'frame_uid', 'image_md5', 'iteration', 'map_epoch')
        for index, receipt in enumerate(receipts):
            missing = [name for name in required
                       if receipt.get(name) is None or
                       (name in ('completion_evidence', 'image_md5')
                        and not receipt.get(name))]
            if missing:
                invalid.append(dict(index=index, missing=missing))
        return ('complete' if not invalid else 'incomplete'), invalid

    def _terminal_supported(self, cameras, watermark):
        """Support domain for terminal: actual admitted watermark, not target 140."""
        if watermark is None:
            return
        md5_counts = {}
        for _, md5 in self._seen:
            md5_counts[md5] = md5_counts.get(md5, 0) + 1
        for cam in cameras:
            key = (int(getattr(cam, 'frame_uid', cam.uid)), cam.image_md5)
            identity = self._seen.get(key)
            if identity is None or identity['status'] != 'admitted':
                continue
            progress = identity.get('progress')
            if progress is None or float(progress) > float(watermark) + 1e-9:
                continue
            if md5_counts.get(cam.image_md5, 0) != 1 or cam.image_md5 in self._ambiguous_md5:
                continue
            yield cam

    def capture_terminal(self, cameras, *, ingest_alive=None):
        """Capture one target-independent terminal state; idempotent.

        The caller stops new optimization/ingestion before invoking this.  The
        snapshot slot synchronizes already-submitted CUDA work under the map
        lock.  A completion at/after the deadline is recorded as
        ``overrun_contaminated``; the map is never rolled back and strict
        same-budget quality adoption is refused.
        """
        with self.map_lock:
            with self.accept_lock:
                cameras = list(cameras)
            if self._terminal is not None:
                return dict(self._terminal)
            if not self.terminal_enabled:
                return None
            if self._closed:
                return None
            deadline = self.common_deadline_ns
            now = time.monotonic_ns()
            if deadline is None:
                self.note_terminal_missing(
                    'deadline_unknown', deadline_known=False, deadline_reached=False,
                    ingest_alive=ingest_alive)
                return None
            if now < int(deadline):
                self.note_terminal_missing(
                    'deadline_not_reached', deadline_known=True, deadline_reached=False,
                    ingest_alive=ingest_alive)
                return None
            if self._terminal_deadline_detected_ns is None:
                self._terminal_deadline_detected_ns = now
            gate_status = None
            if self.stop_gate is not None and getattr(
                    self.stop_gate, 'enabled', False):
                gate_status = self.stop_gate.terminal_status(now=now)
                self.manifest['stop_gate'] = gate_status
                if not gate_status.get('valid'):
                    self.frozen = True
                    self.manifest['stop_status'] = 'insufficient: stop_gate_invalid'
                    self._event('terminal_gate_rejected',
                                reason='stop_gate_invalid',
                                stop_gate=gate_status)
                    self.note_terminal_missing(
                        'stop_gate_invalid', deadline_known=True,
                        deadline_reached=True, ingest_alive=ingest_alive)
                    self._write_manifest()
                    return None
            boundary = self.ledger.summary()
            watermark = boundary.get('consumed_progress_max')
            observed = boundary.get('observed_progress_max', boundary.get('bag_progress_sec'))
            pending = boundary.get('pending_observed', dict(rgb=0, cloud=0))
            if callable(self._ingest_alive_fn):
                try:
                    ingest_alive = bool(self._ingest_alive_fn())
                except Exception:
                    ingest_alive = None
            destination = self.directory / 'terminal'
            destination.mkdir(parents=True, exist_ok=True)
            receipts = list(self._gpu_completions)
            receipt_status, receipt_invalid = self._receipt_validation(receipts)
            map_mutation_after_deadline = bool(self._map_mutation_after_deadline)
            map_mutation_failed = bool(self._map_mutation_failed)
            out_of_bounds = [c for c in receipts if not c['in_window']]
            overrun = bool(out_of_bounds) or map_mutation_after_deadline
            strict_gate = (not overrun) and (not map_mutation_failed) and receipt_status == 'complete'
            terminal = self._event(
                'terminal_watermark',
                deadline_known=True, deadline_reached=True,
                receipt_status=receipt_status, receipt_count=len(receipts),
                map_mutation_after_deadline=map_mutation_after_deadline,
                map_mutation_failed=map_mutation_failed,
                target_progress_sec=watermark,
                target_label='actual_consumed_watermark_not_target_140',
                consumed_progress_max=watermark,
                observed_progress_max=observed,
                bag_progress_sec=boundary.get('bag_progress_sec'),
                pending_observed=pending,
                unknown_counts={key: value for key, value in boundary.get('counts', {}).items()
                                if key.endswith(':unknown')},
                information_boundary=boundary,
                common_deadline_monotonic_ns=deadline,
                deadline_detected_monotonic_ns=self._terminal_deadline_detected_ns,
                map_epoch=int(self.model.map_epoch),
                rgb_update_seq=int(self.ledger.rgb_update_seq),
                iteration=int(self.iteration_ref[0]),
                ingest_alive=ingest_alive,
                boundary_status=boundary.get('boundary_status'),
                provenance_scope=boundary.get('provenance_scope'))
            rows = self.batch('terminal', self._terminal_supported(cameras, watermark),
                              terminal['event_seq'], domain='terminal')
            by_key = {(r['frame_uid'], r['image_md5']): r for r in rows}
            summary_rows = []
            for key, record in self._train_records.items():
                exit_row = record.get('exit')
                exit_row = exit_row[0] if exit_row else None
                terminal_row = by_key.get(key)
                d_raw = d_adopted = None
                if (exit_row and terminal_row and metric_invalid_reasons(exit_row, key[1]) == []
                        and metric_invalid_reasons(terminal_row, key[1]) == []):
                    d_raw = float(exit_row['psnr']) - float(terminal_row['psnr'])
                    if strict_gate:
                        d_adopted = d_raw
                g_raw = None
                first_row = record.get('first')
                first_row = first_row[0] if first_row else None
                if (first_row and exit_row and metric_invalid_reasons(first_row, key[1]) == []
                        and metric_invalid_reasons(exit_row, key[1]) == []):
                    g_raw = float(exit_row['psnr']) - float(first_row['psnr'])
                summary_rows.append(dict(
                    frame_uid=key[0], image_md5=key[1],
                    split=self._seen.get(key, {}).get('split', 'unknown'),
                    G=g_raw, D_terminal_raw=d_raw, D_terminal=d_adopted,
                    strict_same_budget_quality_adopt=(strict_gate and d_adopted is not None),
                    terminal_valid=terminal_row is not None,
                    first_valid=first_row is not None, exit_valid=exit_row is not None,
                    snapshot_digest=(None if terminal_row is None else terminal_row.get('snapshot_digest')),
                    metric_schema=(None if terminal_row is None else terminal_row.get('metric_schema'))))
            self._write_csv(destination / 'measurements.csv', rows)
            self._write_csv(destination / 'train_event_summary.csv', summary_rows)
            terminal_manifest = dict(
                schema='tmr-terminal-v1', kind='terminal', phase='terminal',
                directory='terminal', target_progress_sec=watermark,
                target_label='actual_consumed_watermark_not_target_140',
                common_deadline_monotonic_ns=deadline,
                deadline_known=True, deadline_reached=True,
                deadline_definition=self.manifest.get('common_deadline_definition'),
                deadline_detected_monotonic_ns=self._terminal_deadline_detected_ns,
                capture_monotonic_ns=max((r.get('capture_monotonic_ns') or 0) for r in rows) if rows else None,
                completion_monotonic_ns=(self._gpu_completions[-1]['completion_monotonic_ns']
                                         if self._gpu_completions else None),
                last_completion=(self._gpu_completions[-1] if self._gpu_completions else None),
                completion_evidence=('torch_cuda_synchronize' if self._gpu_completions else None),
                receipt_mapping=receipts,
                receipt_count=len(receipts), receipt_status=receipt_status,
                receipt_invalid=receipt_invalid,
                out_of_bounds_completions=out_of_bounds,
                map_mutation_after_deadline=map_mutation_after_deadline,
                map_mutation_failed=map_mutation_failed,
                map_mutation_failures=list(self._map_mutation_failures),
                stop_gate_enabled=bool(gate_status is not None),
                stop_gate_valid=(None if gate_status is None
                                 else bool(gate_status.get('valid'))),
                stop_gate=gate_status,
                map_mutation_failure_count=len(self._map_mutation_failures),
                map_mutations=list(self._map_mutations),
                map_write_rejections=list(self._map_write_rejections),
                map_write_rejection_count=len(self._map_write_rejections),
                overrun_contaminated=overrun,
                terminal_measurements_nonempty=bool(rows),
                quality_adopt=(strict_gate and any(
                    x['D_terminal'] is not None for x in summary_rows)),
                strict_same_budget_quality_adopt=(strict_gate and any(
                    x['D_terminal'] is not None for x in summary_rows)),
                ingest_alive=ingest_alive,
                admitted_progress_max=watermark,
                consumed_progress_max=watermark,
                observed_progress_max=observed,
                bag_progress_sec=boundary.get('bag_progress_sec'),
                consumed_before_target=boundary.get('consumed_before_target'),
                pending_observed=pending,
                unknown_counts={key: value for key, value in boundary.get('counts', {}).items()
                                if key.endswith(':unknown')},
                information_boundary=boundary,
                map_epoch=int(self.model.map_epoch), iteration=int(self.iteration_ref[0]),
                snapshot_epoch=int(self.model.map_epoch),
                rgb_update_seq=int(self.ledger.rgb_update_seq),
                n_gaussians=(rows[0].get('n_gaussians') if rows else None),
                snapshot_digest=(rows[0].get('snapshot_digest') if rows else None),
                map_content_digest=(rows[0].get('map_content_digest') if rows else None),
                digest_protocol=(rows[0].get('digest_protocol') if rows else None),
                n_supported=len(rows), n_train_summaries=len(summary_rows),
                n_D_terminal_non_null=sum(x['D_terminal'] is not None for x in summary_rows),
                n_G_non_null=sum(x['G'] is not None for x in summary_rows),
                hist60_applicability=self._hist60_applicability(),
                target_rows_status='independent; 120/140 missing rows remain separate',
                support_domain_semantics='admitted cameras with progress <= actual consumed watermark; no target substitution',
                event_seq=terminal['event_seq'])
            (destination / 'manifest.json').write_text(
                json.dumps(_json_safe(terminal_manifest), indent=2, sort_keys=True, allow_nan=False) + '\n')
            self.manifest['terminal'] = terminal_manifest
            if overrun:
                self.manifest['terminal_quality_status'] = (
                    'overrun_contaminated; strict adoption false')
            elif map_mutation_failed:
                self.manifest['terminal_quality_status'] = (
                    'map_mutation_failed; strict adoption false')
            elif receipt_status != 'complete':
                self.manifest['terminal_quality_status'] = (
                    'insufficient completion receipt; strict adoption false')
            elif not terminal_manifest['strict_same_budget_quality_adopt']:
                self.manifest['terminal_quality_status'] = (
                    'no adopted terminal measurement; strict adoption false')
            else:
                self.manifest['terminal_quality_status'] = 'strict adoption eligible'
            self._write_manifest()
            self._terminal = terminal_manifest
            return dict(terminal_manifest)

    def _finalize_missing_targets(self, reason):
        """Record uncaptured targets as missing; never extend the budget."""
        remaining_targets = self.targets[self.target_index:]
        for target in remaining_targets:
            self.manifest['checkpoints'].append(dict(
                target_progress_sec=float(target), terminal=(target == self.targets[-1]),
                captured=False, missing_reason=reason, coverage={},
                information_boundary=self.ledger.summary(),
                map_epoch=int(self.model.map_epoch), event_seq=None,
                alignment_status='missing'))
        self.target_index = len(self.targets)
        if self.targets:
            self.ledger.target = self.targets[-1]
        self.frozen = True
        self.deadline_reason = reason
        self.manifest['stop_status'] = 'insufficient: %s' % reason
        self.manifest['all_target_barriers_captured'] = False
        self._event('measurement_stopped', reason=reason,
                    captured_targets=[c['target_progress_sec'] for c in self.manifest['checkpoints'] if c.get('captured')],
                    missing_targets=[c['target_progress_sec'] for c in self.manifest['checkpoints'] if not c.get('captured')])
        self._write_manifest()

    def poll_checkpoint(self):
        # D4_LOCK: stop/join camera ingestion before taking map_lock, so the
        # camera thread can never be waiting on a lock held by this join.
        now_ns = time.monotonic_ns()
        deadline_due = (self.common_deadline_ns is not None
                        and now_ns >= int(self.common_deadline_ns))
        if deadline_due and self.before_terminal is not None:
            try:
                self.before_terminal()
            except Exception as exc:
                self._event('terminal_stop_ingest_failed', error=repr(exc)[:200])
        # GS-S3 CPU follow-up: skip the Gaussian writer lock when this poll has
        # no boundary/snapshot work.  The pre-check mirrors exactly the three
        # in-lock branches; every due branch still enters the original locked
        # body unchanged, and the body re-reads the clock so a deadline that
        # passes while waiting is still handled with the old semantics.
        budget_origin = getattr(self, 'ready_monotonic_ns', self.started_monotonic_ns)
        wall_due = (not self.frozen and budget_origin is not None
                    and (now_ns - budget_origin) / 1e9 >= self.wall_budget_sec)
        pending_due = (not self.frozen
                       and self.pending_topics == {'rgb', 'cloud'})
        if not (deadline_due or wall_due or pending_due):
            return None
        with self.map_lock:
            if self.common_deadline_ns is not None:
                if time.monotonic_ns() >= self.common_deadline_ns:
                    # KF-STOP: seal the gate before terminal capture.  The
                    # capture itself consumes the live final gate status under
                    # this same map lock; a failed/active/late gate never
                    # reaches fixed-40.
                    if self.stop_gate is not None and getattr(
                            self.stop_gate, 'enabled', False) and self.stop_gate.bound:
                        self.stop_gate.close()
                    # Terminal is captured at the first deadline detection,
                    # before target finalization and before any later evaluation.
                    if self.terminal_enabled:
                        self.capture_terminal(self.archived_cameras())
                    if not self.frozen:
                        if self.pending_topics == {'rgb', 'cloud'} and self.target_index == len(self.targets) - 1:
                            return self.checkpoint(self.archived_cameras())
                        self._finalize_missing_targets('common deadline reached before all checkpoints')
                        return []
            budget_origin = getattr(self, 'ready_monotonic_ns', self.started_monotonic_ns)
            if not self.frozen and budget_origin is not None and (time.monotonic_ns()-budget_origin)/1e9 >= self.wall_budget_sec:
                self.frozen = True
                self.manifest['stop_status'] = 'insufficient: diagnostic wall budget exhausted before remaining barriers'
                self._event('measurement_stopped',reason=self.manifest['stop_status'])
                self._write_manifest()
                return []
            if not self.frozen and self.pending_topics == {'rgb','cloud'}:
                return self.checkpoint(self.archived_cameras())
        return None

    def bind_r4_ready(self, ready_ns):
        """Explicit protocol switch; startup remains separately bounded by caller."""
        expected = expected_r3_wall_budget_sec(self.config)
        if self.wall_budget_sec != expected:
            raise ValueError('R4 requires wall_budget_sec=%.9f from ready '
                             '(explicit deadline or legacy 150s); got %.9f'
                             % (expected, self.wall_budget_sec))
        self.ready_monotonic_ns = int(ready_ns)
        self.manifest.update(ready_monotonic_ns=int(ready_ns),
                             wall_budget_semantics='R4: ready+5s warmup then%.9fs; hard update deadline ready+%.9fs'
                             % (expected - 5.0, expected),
                             previous_wall_budget_semantics='R3 diagnostic construction budget',
                             startup_elapsed_sec=(ready_ns-self.started_monotonic_ns)/1e9)
        self._write_manifest()

    def _write_manifest(self):
        (self.directory / 'manifest.json').write_text(json.dumps(self.manifest, indent=2, sort_keys=True) + '\n')

    def _event(self, event, cam=None, **extra):
        self.seq += 1
        row = dict(schema=SCHEMA, event_seq=self.seq, event=event, monotonic_ns=time.monotonic_ns(),
                   iteration=int(self.iteration_ref[0]), map_epoch=int(self.model.map_epoch))
        if cam is not None:
            row.update(frame_uid=int(getattr(cam, 'frame_uid', cam.uid)), image_md5=cam.image_md5)
        row.update(extra)
        self.events.write(json.dumps(row, sort_keys=True) + '\n')
        self.events.flush()
        return row

    def state_info(self):
        return dict(self.ledger.summary(), map_epoch=int(self.model.map_epoch), iteration=int(self.iteration_ref[0]),
                    base_information_status=self.config.get('base_information_status', 'unknown'))

    @staticmethod
    def _evaluate(state, cameras):
        import torch
        from gaussian_renderer import render
        model, pipe, background = render_inputs(state)
        try:
            with torch.no_grad():
                for cam in cameras:
                    rgb = render(cam, model, pipe, background,
                                 scaling_modifier=state['renderer']['scaling_modifier'])['render']
                    yield cam, metric_record(torch.clamp(rgb,0.,1.),
                                             torch.clamp(cam.original_image.to(rgb.device),0.,1.),
                                             image_md5=cam.image_md5)
                    del rgb
        finally:
            del model, pipe, background

    def batch(self, phase, cameras, event_seq=None, domain=None):
        """Render one batch from one state; return scalars only, never tensors."""
        rows, attempted = [], []
        with self.map_lock:
            started = time.monotonic_ns()
            failure = None
            try:
                with self.slot.capture(self.model, self.map_lock, self.pipe, self.background,
                                       self.state_info, scaling_modifier=1., phase=phase) as (state, costs):
                    try:
                        digest = state_digest(state)
                        content_digest = map_content_digest(state)
                        if phase == 'terminal':
                            # Retain the exact detached CPU snapshot for the
                            # post-deadline fixed-40/alternative batches.
                            self._terminal_state = state
                        def tracked_cameras():
                            for current in cameras:
                                attempted.append(dict(frame_uid=int(getattr(current,'frame_uid',current.uid)),
                                                      image_md5=current.image_md5))
                                yield current
                        consumer = self.evaluate(state, tracked_cameras())
                        try:
                            for cam, metrics in consumer:
                                row = dict(schema=SCHEMA, phase=phase, domain=domain,
                                           split=self._seen.get((int(getattr(cam,'frame_uid',cam.uid)),cam.image_md5),{}).get('split','unknown'),
                                           frame_uid=int(getattr(cam, 'frame_uid', cam.uid)), image_md5=cam.image_md5,
                                           event_seq=event_seq, snapshot_digest=digest,
                                           map_content_digest=content_digest,
                                           digest_protocol=DIGEST_PROTOCOL,
                                           n_gaussians=state['n_gaussians'], capture_monotonic_ns=state['capture_monotonic_ns'],
                                           **state['metadata'])
                                row.update(metrics)
                                invalid=metric_invalid_reasons(row,cam.image_md5)
                                row['raw_valid']=metrics.get('valid')
                                row['invalid_reasons']=';'.join(invalid)
                                row['valid']=not invalid
                                row['measurement_status']='invalid_rgb' if invalid else 'measured'
                                rows.append(row)

                        finally:
                            if hasattr(consumer, 'close'):
                                consumer.close()
                            del consumer
                        if state_digest(state) != digest:
                            raise ValueError('snapshot mutated by consumer')
                        # Consumers are closed before deleting owned state and releasing lease.
                    except (RuntimeError,ValueError,MemoryError) as error:
                        failure=str(error)
                        # Exception tracebacks can otherwise retain the consumer's
                        # snapshot argument after the run-wide lease reopens.
                        error.__traceback__=None
                    finally:
                        del state
                if failure is not None:
                    self._event('snapshot_missing',phase=phase,reason=failure,
                                total_ms=(time.monotonic_ns()-started)/1e6)
                    self._note_snapshot_missing_stop(failure)
                    return []
                for row in rows:
                    self.measurements.write(json.dumps(_json_safe(row), sort_keys=True,allow_nan=False) + '\n')
                self._event('snapshot_completed', phase=phase, costs=costs,
                            total_ms=(time.monotonic_ns() - started) / 1e6)
            except (RuntimeError, ValueError, MemoryError) as exc:
                failure=str(exc)
                extra={}
                detail=getattr(exc, 'diagnostic', None)
                if detail is not None:
                    extra['failure_detail']=detail
                self._event('snapshot_missing', phase=phase, reason=str(exc),
                            total_ms=(time.monotonic_ns() - started) / 1e6, **extra)
                self._note_snapshot_missing_stop(str(exc))
                return []
            finally:
                self._last_batch_attempts=[]
                by_key={(r['frame_uid'],r['image_md5']):r for r in rows}
                for attempt in attempted:
                    row=by_key.get((attempt['frame_uid'],attempt['image_md5']))
                    reason=failure or ('missing_metric' if row is None else row.get('invalid_reasons',''))
                    detail=dict(attempt,phase=phase,event_seq=event_seq,
                                status='batch_failed' if failure else 'invalid' if reason else 'valid',
                                failure_reason=reason,metric=row)
                    self._last_batch_attempts.append(detail)
                    self.attempts.write(json.dumps(_json_safe(detail),sort_keys=True,allow_nan=False)+'\n')
                self.attempts.flush()
                self.measurements.flush()
        return rows

    def batch_from_state(self, state, phase, cameras, event_seq=None, domain=None):
        """Render from an already-frozen detached state; never recapture live model."""
        if state is None:
            raise ValueError('frozen snapshot state is missing')
        rows, attempted = [], []
        started = time.monotonic_ns()
        digest = state_digest(state)
        content_digest = map_content_digest(state)

        def tracked_cameras():
            for current in cameras:
                attempted.append(dict(frame_uid=int(getattr(current, 'frame_uid', current.uid)),
                                      image_md5=current.image_md5))
                yield current

        consumer = self.evaluate(state, tracked_cameras())
        try:
            for cam, metrics in consumer:
                row = dict(schema=SCHEMA, phase=phase, domain=domain,
                           split=self._seen.get((int(getattr(cam, 'frame_uid', cam.uid)), cam.image_md5), {}).get('split', 'unknown'),
                           frame_uid=int(getattr(cam, 'frame_uid', cam.uid)), image_md5=cam.image_md5,
                           event_seq=event_seq, snapshot_digest=digest,
                           map_content_digest=content_digest,
                           digest_protocol=DIGEST_PROTOCOL,
                           n_gaussians=state['n_gaussians'],
                           capture_monotonic_ns=state['capture_monotonic_ns'],
                           **state['metadata'])
                row.update(metrics)
                invalid = metric_invalid_reasons(row, cam.image_md5)
                row['raw_valid'] = metrics.get('valid')
                row['invalid_reasons'] = ';'.join(invalid)
                row['valid'] = not invalid
                row['measurement_status'] = 'invalid_rgb' if invalid else 'measured'
                rows.append(row)
        finally:
            if hasattr(consumer, 'close'):
                consumer.close()
            del consumer
        if state_digest(state) != digest:
            raise ValueError('frozen snapshot mutated by consumer')
        for row in rows:
            self.measurements.write(json.dumps(_json_safe(row), sort_keys=True, allow_nan=False) + '\n')
        self._event('snapshot_completed', phase=phase,
                    total_ms=(time.monotonic_ns() - started) / 1e6,
                    reused_terminal_snapshot=True)
        self.measurements.flush()
        return rows

    def note_lifecycle(self, phase, cam, rec):
        """Called inside the same map critical section as the real event."""
        md5 = cam.image_md5
        if md5 not in self.train_md5s:
            return
        if md5 in self._ambiguous_md5:
            self._event('ambiguous_identity',cam,lifecycle_phase=phase)
            return
        state = self._train_records.setdefault((int(getattr(cam, 'frame_uid', cam.uid)), md5), {})
        event = self._event(phase, cam, n_updates=int(rec['n_updates']),
                            optimizer_verification_ms=getattr(self.model,'_r3_optimizer_verification_ms',None) if phase=='optimized' else None)
        if phase == 'entry':
            state.setdefault('entry_seq', event['event_seq'])
        elif phase == 'selected' and 'first_selection_seq' not in state:
            state['first_selection_seq'] = event['event_seq']
            state['first_after_exit'] = 'exit_seq' in state
            state['first'] = self.batch('first', [cam], event['event_seq'])
        elif phase == 'optimized':
            state.setdefault('first_optimizer_completed_seq', event['event_seq'])
            state['n_updates_total'] = int(rec['n_updates'])
        elif phase == 'exit' and 'exit_seq' not in state:
            state.update(exit_seq=event['event_seq'], n_updates_at_exit=int(rec['n_updates']))
            state['exit'] = self.batch('exit', [cam], event['event_seq'])

    def note_skip(self, cam, reason):
        with self.map_lock:
            self._event('skipped', cam, skip_reason=str(reason))

    def accept_camera(self, cam, split):
        with self.accept_lock:
            self._accept_camera_locked(cam, split)

    def _accept_camera_locked(self, cam, split):
        # Store only compact identity/progress evidence. Camera ownership stays
        # with Provider/stack/history; final callers supply lazy archived cameras.
        md5 = cam.image_md5
        # Frozen train40/CAL21/HIST60 identities plus every actual hold-out
        # (split=test) frame the Provider reached: the recent/cumulative domains
        # are selected from what actually arrived, not from the CAL21 subset.
        if split == 'test' or any(md5 in values for values in self.domains.values()):
            key = (int(getattr(cam, 'frame_uid', cam.uid)), md5)
            previous=self._md5_occurrence.get(md5)
            if previous is not None and previous != key:
                self._ambiguous_md5.add(md5)
                self._event('ambiguous_identity',cam,reason='same measured MD5 with distinct occurrence')
                return
            self._md5_occurrence[md5]=key
            if key in self._seen:
                raise ValueError('duplicate measured occurrence')
            self._seen[key] = dict(split=split, **self.ledger.classify('rgb', cam))
            self.ledger.note_identity(key, split)
            self.history.add(cam, split)

    def archived_cameras(self):
        with self.accept_lock:
            items = list(self._seen)
        for uid, _ in items:
            yield self.history.camera(uid)

    def checkpoint(self, cameras):
        """Caller supplies all observed frozen cameras lazily after stopping flow.

        Missing identities remain missing. No future views are synthesized.
        All domains share one snapshot/render per occurrence.
        """
        with self.map_lock:
            with self.accept_lock:
                cameras = list(cameras)
            if self.frozen:
                raise RuntimeError('R3 checkpoint already finalized')
            terminal = self.target_index == len(self.targets)-1
            self.frozen = terminal
            current_target = self.ledger.target
            phase = 'final' if terminal else 'checkpoint_120'
            destination = self.directory if len(self.targets)==1 else self.directory / ('checkpoint_%g' % current_target)
            destination.mkdir(parents=True,exist_ok=True)
            final = self._event('final_watermark' if terminal else 'checkpoint_watermark', target_progress_sec=current_target)
            md5_counts = {}
            for _, md5 in self._seen:
                md5_counts[md5] = md5_counts.get(md5, 0) + 1
            def supported():
                for cam in cameras:
                    key = (int(getattr(cam, 'frame_uid', cam.uid)), cam.image_md5)
                    identity = self._seen.get(key)
                    if identity is not None and identity['status'] == 'admitted' and md5_counts[cam.image_md5] == 1 and cam.image_md5 not in self._ambiguous_md5:
                        yield cam
            rows = self.batch(phase, supported(), final['event_seq'])
            by_key = {(r['frame_uid'], r['image_md5']): r for r in rows}
            attempted_keys={(r['frame_uid'],r['image_md5']) for r in self._last_batch_attempts}
            valid_train_keys=set()
            for key,record in self._train_records.items():
                if not _triplet_reasons(record,by_key.get(key),key[1]):
                    entry,first,exit_seq=(record.get(k) for k in ('entry_seq','first_selection_seq','exit_seq'))
                    if (entry is not None and first is not None and exit_seq is not None
                            and entry <= first < exit_seq <= final['event_seq']):
                        valid_train_keys.add(key)
            coverage = {}
            for domain in DOMAINS:
                selected, observed_keys = [], set()
                dynamic_domain = domain in ('recent_holdout_10s', 'cumulative_holdout')
                for key, identity in self._seen.items():
                    uid, md5 = key
                    split = identity['split']
                    progress = identity['progress']
                    support = (domain in ('train40', 'hist60') and split == 'train' and md5 in self.domains[domain]
                               or domain == 'cal21' and split == 'test' and md5 in self.domains['cal21']
                               or dynamic_domain and split == 'test' and progress is not None
                                  and progress <= self.ledger.target
                                  and (domain == 'cumulative_holdout' or progress >= self.ledger.target - 10.))
                    if support:
                        observed_keys.add(key)
                        if key in by_key:
                            selected.append(dict(by_key[key],domain=domain))
                path = destination / (domain + '.csv')
                self._write_csv(path, selected)
                frozen_n = len(self.domains.get(domain, self.domains['holdout']))
                hist60_contract = self._hist60_applicability() if domain == 'hist60' else None
                expected = (None if dynamic_domain
                            else (hist60_contract['required_for_contract']
                                  if hist60_contract and hist60_contract['required_for_contract'] is not None
                                  else max(frozen_n, dict(train40=self.expected_train40,cal21=21,hist60=60).get(domain,0))))
                valid_final=[r for r in selected if not metric_invalid_reasons(r,r['image_md5'])]
                measured=[r for r in valid_final if domain != 'train40' or (r['frame_uid'],r['image_md5']) in valid_train_keys]
                if dynamic_domain:
                    status = 'empty' if not measured else 'observed_actual_holdout'
                else:
                    status = 'insufficient' if not measured or len(measured) < expected else 'observed_frozen_support'
                coverage[domain] = dict(n_measured=len(measured),n_valid_final=len(valid_final),
                                        n_observed=len(observed_keys),n_attempted=len(observed_keys & attempted_keys),
                                        n_invalid_final=sum(bool(metric_invalid_reasons(r,r['image_md5'])) for r in selected),
                                        n_failed_attempts=len((observed_keys & attempted_keys)-set(by_key)),
                                        n_incomplete_triplets=len(valid_final)-len(measured) if domain=='train40' else 0,
                                        count_semantics=('actual test-split RGB holdout reached up to cutoff; no frozen denominator'
                                                         if dynamic_domain else
                                                         'train40 requires valid ordered first/exit/final; other domains require valid final'),
                                        expected_frozen=frozen_n, required_for_contract=expected,
                                        denominator_semantics=('actual observed holdout at cutoff; empty stays empty'
                                                               if dynamic_domain else 'frozen identity denominator'),
                                        status=status,
                                        md5s=[r['image_md5'] for r in measured],
                                        invalid_md5s=[r['image_md5'] for r in selected if metric_invalid_reasons(r,r['image_md5'])])
                if hist60_contract is not None:
                    coverage[domain].update(hist60_contract)
            triples = []
            for key, record in self._train_records.items():
                record = dict(record)
                total = record.get('n_updates_total', 0)
                at_exit = record.get('n_updates_at_exit')
                record.update(frame_uid=key[0], image_md5=key[1], final_seq=final['event_seq'],
                              watermark_is_final=terminal, checkpoint_progress_sec=current_target,
                              n_updates_total=total, n_updates_after_exit=None if at_exit is None else total - at_exit)
                record['status'] = ('right_censored' if at_exit is None else 'first_after_exit' if record.get('first_after_exit')
                                    else 'never_selected' if 'first_selection_seq' not in record
                                    else 'insufficient_snapshot' if not record.get('first') or not record.get('exit') or key not in by_key
                                    else 'ordered')
                record['lifecycle_status']=record['status']
                record['G']=record['D']=None
                stage_errors=_triplet_reasons(record,by_key.get(key),key[1])
                record['metric_failure_reasons']=json.dumps(stage_errors,sort_keys=True) if stage_errors else ''
                if any(not all('missing' in reason for reason in reasons) for reasons in stage_errors.values()):
                    record['status']='insufficient_metric'
                record['first_optimizer_status'] = 'completed' if 'first_optimizer_completed_seq' in record else 'selected_without_update' if 'first_selection_seq' in record else 'never_selected'
                if record['status'] == 'ordered':
                    entry, first, exit_seq = record.get('entry_seq'), record.get('first_selection_seq'), record['exit_seq']
                    if entry is None or not entry <= first < exit_seq <= record['final_seq']:
                        record['status'] = 'invalid_event_order'
                    else:
                        record['G'] = record['exit'][0]['psnr'] - record['first'][0]['psnr']
                        record['D'] = record['exit'][0]['psnr'] - by_key[key]['psnr']
                record.pop('first', None)
                record.pop('exit', None)
                triples.append(record)
            self._write_csv(destination / 'train_event_summary.csv', triples)
            observed_progress = self.ledger.observed_progress_max
            self.manifest.update(coverage=coverage, information_boundary=self.ledger.summary(),
                                 final_event_seq=final['event_seq'] if terminal else None,
                                 target_alignment_status='insufficient' if observed_progress is None or abs(observed_progress - self.ledger.target) > .5 else 'within_0.5s')
            if terminal:
                self.manifest['stop_status'] = 'terminal barrier captured; source/coverage/alignment requirements still separate'
            self.manifest['checkpoints'].append(dict(target_progress_sec=current_target,terminal=terminal,
                                                     captured=True,
                                                     coverage=coverage,information_boundary=self.ledger.summary(),
                                                     map_epoch=int(self.model.map_epoch),event_seq=final['event_seq'],
                                                     alignment_status=self.manifest['target_alignment_status']))
            if not terminal:
                self.target_index += 1
                self.ledger.target = self.targets[self.target_index]
                self.pending_topics.clear()
                self._event('target_advanced',target_progress_sec=self.ledger.target)
            self._write_manifest()
            return rows

    @staticmethod
    def _write_csv(path, rows):
        fields = sorted(set().union(*(row.keys() for row in rows))) if rows else ['measurement_status']
        with open(path, 'w', newline='') as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def close(self):
        if self._closed:
            return
        self.manifest['ambiguous_md5s'] = sorted(self._ambiguous_md5)
        self.manifest['information_boundary'] = self.ledger.summary()
        # Row count is not capture evidence: missing targets are appended as
        # captured=false rows. Empty/missing checkpoints must not pass.
        captured = [bool(c.get('captured')) for c in self.manifest['checkpoints']]
        self.manifest['checkpoint_captured'] = any(captured)
        self.manifest['all_target_barriers_captured'] = (
            bool(self.targets) and len(captured) == len(self.targets) and all(captured))
        self._write_manifest()
        self.events.close()
        self.measurements.close()
        self.attempts.close()
        self.ledger.close()
        self.history.close()
        self._terminal_state = None
        self._closed = True
