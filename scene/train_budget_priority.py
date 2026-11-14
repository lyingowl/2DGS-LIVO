"""Pure under-budget camera priority used by GS-B2.

GS-B1 restricted the train-admission rate so that accepted frames received more
optimizer updates.  GS-B2 keeps that admission policy and changes only the
selection order: after the existing "one attempt per newly accepted frame"
priority, pick the live window frame that still has the fewest *effective*
R4 ``optimizer_completed`` events below a target.  Ties go to the newer source
time.  When every live frame reached the target, the caller falls back to the
legacy stack sampler.

Only effective completions count.  ``selected`` events and failed/skipped
attempts are not progress: a frame that is handed out ``max_stalled_attempts``
times in a row without an effective completion leaves the under-budget pool
(the legacy sampler may still pick it, and a later real completion re-admits
it).  Everything here is pure Python so the CPU check can exercise the ordering
without ROS, CUDA or the training loop.

Defaults are off (``enabled=False``) and preserve the GS-B1 behaviour exactly.
"""
import math

DEFAULT_TARGET_UPDATES = 20
DEFAULT_MAX_STALLED_ATTEMPTS = 3


def _finite_source_ts(value):
    try:
        ts = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(ts) or ts <= 0.0:
        return None
    return ts


def choose_underbudget(candidates, target_updates, max_stalled_attempts):
    """Return the chosen candidate dict, or ``None`` when the pool is empty.

    ``candidates`` entries must provide ``uid``, ``completions``,
    ``stalled_attempts``, ``source_ts`` and ``acceptance_index``.  Ordering is
    (fewest completions, newer source time, later acceptance); a missing or
    non-finite source time sorts as oldest and never invents a timestamp.
    """
    target = int(target_updates)
    max_stalled = int(max_stalled_attempts)
    if target <= 0 or max_stalled <= 0:
        raise ValueError('target_updates and max_stalled_attempts must be positive')
    eligible = [c for c in candidates
                if int(c['completions']) < target
                and int(c.get('stalled_attempts', 0)) < max_stalled]
    if not eligible:
        return None

    def key(c):
        ts = _finite_source_ts(c.get('source_ts'))
        newer = 0.0 if ts is None else ts
        return (int(c['completions']), -newer, -int(c.get('acceptance_index', 0)))

    return min(eligible, key=key)


class UnderbudgetSelector:
    """State machine for the GS-B2 under-budget selection policy."""

    def __init__(self, target_updates=DEFAULT_TARGET_UPDATES,
                 max_stalled_attempts=DEFAULT_MAX_STALLED_ATTEMPTS, log=None):
        self.target_updates = int(target_updates)
        self.max_stalled_attempts = int(max_stalled_attempts)
        if self.target_updates <= 0 or self.max_stalled_attempts <= 0:
            raise ValueError('target_updates and max_stalled_attempts must be positive')
        self._log = log
        self._stalled = {}
        self._attempts = {}
        self._source_ts = {}
        self._records = {}
        self._exited = {}
        self.selected = 0

    def candidate(self, snapshot):
        """Pick one live candidate from ``snapshot`` and charge one attempt.

        ``snapshot`` is a list of dicts with ``uid``, ``completions``,
        ``source_ts`` and ``acceptance_index``.  Returns the chosen dict or
        ``None``; the caller owns the corresponding live Camera.
        """
        rows = []
        for entry in snapshot:
            uid = int(entry['uid'])
            source = _finite_source_ts(entry.get('source_ts'))
            record = self._records.setdefault(uid, dict(
                uid=uid, source_ts=source, completions=0,
                attempts=0, stalled=0, exited=False,
                exited_after_attempt=None, exit_count=0))
            if source is not None:
                record['source_ts'] = source
            record['completions'] = int(entry['completions'])
            stalled = int(self._stalled.get(uid, 0))
            if stalled >= self.max_stalled_attempts and not record['exited']:
                record['exited'] = True
                record['exited_after_attempt'] = record['attempts']
                record['exit_count'] = int(record.get('exit_count', 0)) + 1
                self._exited[uid] = record
                self._emit('[B2][underbudget_exit] uid=%d completions=%d attempts=%d '
                           'stalled=%d' % (uid, record['completions'],
                                           record['attempts'], stalled))
            rows.append(dict(uid=uid, completions=record['completions'],
                             stalled_attempts=stalled,
                             source_ts=record['source_ts'],
                             acceptance_index=int(entry.get('acceptance_index', 0))))
        chosen = choose_underbudget(rows, self.target_updates,
                                     self.max_stalled_attempts)
        if chosen is None:
            return None
        uid = int(chosen['uid'])
        self._attempts[uid] = self._attempts.get(uid, 0) + 1
        self._stalled[uid] = self._stalled.get(uid, 0) + 1
        record = self._records[uid]
        record['attempts'] = self._attempts[uid]
        record['stalled'] = self._stalled[uid]
        record['exited'] = False
        record['exited_after_attempt'] = None
        self._exited.pop(uid, None)
        self.selected += 1
        self._emit('[B2][underbudget_select] uid=%d completions=%d attempts=%d stalled=%d'
                   % (uid, chosen['completions'], record['attempts'], record['stalled']))
        return chosen

    def note_effective_completion(self, uid, completions=None):
        """Reset the stall streak after a real R4 optimizer completion."""
        uid = int(uid)
        self._stalled[uid] = 0
        record = self._records.get(uid)
        if record is not None:
            record['stalled'] = 0
            record['exited'] = False
            record['exited_after_attempt'] = None
            if completions is not None:
                record['completions'] = int(completions)
        self._exited.pop(uid, None)

    def stats(self):
        records = []
        for uid in sorted(self._records):
            record = dict(self._records[uid])
            record['completions'] = int(record.get('completions', 0))
            records.append(record)
        return dict(
            schema='gs-b2-underbudget-selector-v1',
            enabled=True,
            target_updates=self.target_updates,
            max_stalled_attempts=self.max_stalled_attempts,
            selected=self.selected,
            tracked=len(records),
            exited_now=len(self._exited),
            exit_events=sum(int(r.get('exit_count', 0)) for r in records),
            records=records,
        )

    def _emit(self, message):
        if self._log is not None:
            self._log(message)
