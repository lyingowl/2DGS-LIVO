"""CPU regression tests for the SLAM-POSE-R2 resource stop."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from run_batch import MAX_RESERVED_MIB, MIB, TelemetryGateError, check_reserved_memory


class ReservedMemoryTest(unittest.TestCase):
    def test_first_committed_over_limit_sample(self):
        limit = MAX_RESERVED_MIB * MIB
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "events.sqlite3"
            self.assertEqual(check_reserved_memory(path, 0), 0)
            with closing(sqlite3.connect(str(path))) as writer:
                writer.execute("PRAGMA journal_mode=WAL")
                self.assertEqual(check_reserved_memory(path, 0), 0)
                writer.execute("CREATE TABLE events (event_id INTEGER PRIMARY KEY, stage TEXT, payload TEXT)")

                def record(event_id, stage="resources", **details):
                    sample = dict(event_id=event_id, stage=stage, **details)
                    writer.execute("INSERT INTO events VALUES (?, ?, ?)", (event_id, stage, json.dumps(sample)))
                    return sample

                record(1, whole_card_peak_bytes=limit + MIB)
                record(2, cuda_peak_reserved_bytes=limit)
                record(3, stage="optimizer_completed", cuda_peak_reserved_bytes=limit + MIB)
                writer.commit()
                cursor = check_reserved_memory(path, 0)
                self.assertEqual(cursor, 3)

                first = record(4, cuda_peak_reserved_bytes=limit + 1)
                self.assertEqual(check_reserved_memory(path, cursor), cursor)
                record(5, cuda_peak_reserved_bytes=limit + MIB)
                writer.commit()
                with self.assertRaises(TelemetryGateError) as raised:
                    check_reserved_memory(path, cursor)
                self.assertEqual(raised.exception.path, path)
                self.assertEqual(raised.exception.sample, first)


if __name__ == "__main__":
    unittest.main()
