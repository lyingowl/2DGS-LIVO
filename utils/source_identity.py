"""Frozen source-RGB identity/split map for the M2V runner.

The manifest is derived once by ``scripts/tmr_v2_current_bag_index.py`` from the
bag RGB records (source ordinal), never from Provider arrival counts.  Runtime
lookup requires both the frozen bag record index and the actual image MD5 to
match, so a dropped/reordered/flushed message cannot shift another record onto
a different split.  Missing or ambiguous identities are unknown, not re-counted.
"""
import json
from pathlib import Path


SCHEMA = 'tmr-v2-identity-split-v1'
CROSS_SCHEMA = 'cross-c1-identity-split-v1'


class SourceSplitIndex:
    def __init__(self, payload, path=None):
        schema = payload.get('schema')
        if schema not in (SCHEMA, CROSS_SCHEMA):
            raise ValueError('unsupported source identity schema')
        self.path = None if path is None else str(path)
        self.cross_sequence = schema == CROSS_SCHEMA
        self.bag_sha256 = payload.get('bag_sha256')
        if not self.cross_sequence and not self.bag_sha256:
            raise ValueError('source identity manifest is missing bag_sha256')
        self.records = {}
        self.md5_records = {}
        for row in payload.get('records', []):
            index = int(row['record_index'])
            self.records[index] = row
            if row.get('image_md5'):
                self.md5_records.setdefault(row['image_md5'], []).append(index)

    @classmethod
    def load(cls, path):
        with open(path) as stream:
            return cls(json.load(stream), path)

    def _resolve_cross_sequence(self, provenance):
        """CROSS-C1 identity: (topic, source_ns, frame_index) + derived record.

        No payload hash is used.  The publisher sidecar has already matched the
        received message by exact header + wire sequence; it hands over the
        derived bag record index.  The frozen row for that record supplies the
        original source_ns, frame_index, topic and split, so a reordered or
        dropped message cannot borrow another row's split.
        """
        if not isinstance(provenance, dict):
            return None, 'missing_record_provenance'
        raw_index = provenance.get('bag_record_index')
        if raw_index is None:
            return None, 'missing_record_index'
        try:
            index = int(raw_index)
        except (TypeError, ValueError):
            return None, 'invalid_record_index'
        row = self.records.get(index)
        if row is None:
            return None, 'record_not_in_frozen_index'
        if row.get('topic') != '/rgb_img':
            return None, 'unexpected_record_topic'
        if row.get('split') not in ('train', 'test'):
            return None, 'unknown_split'
        return dict(row), None

    def resolve(self, image_md5, provenance):
        """Return the frozen row or a fail-closed unknown reason.

        The record index is taken only from the declared publisher sidecar.  A
        header-only or counter-based fallback is deliberately absent.
        """
        if self.cross_sequence:
            return self._resolve_cross_sequence(provenance)
        if not isinstance(provenance, dict):
            return None, 'missing_record_provenance'
        if provenance.get('bag_sha256') != self.bag_sha256:
            return None, 'provenance_bag_sha256_mismatch'
        raw_index = provenance.get('bag_record_index')
        if raw_index is None:
            return None, 'missing_record_index'
        try:
            index = int(raw_index)
        except (TypeError, ValueError):
            return None, 'invalid_record_index'
        row = self.records.get(index)
        if row is None:
            return None, 'record_not_in_frozen_index'
        if row.get('image_md5') != image_md5:
            return None, 'image_md5_record_mismatch'
        if row.get('ambiguous'):
            return None, 'ambiguous_source_identity'
        if row.get('split') not in ('train', 'test'):
            return None, 'unknown_split'
        return dict(row), None


def load_identity_split(path):
    return None if not path else SourceSplitIndex.load(path)
