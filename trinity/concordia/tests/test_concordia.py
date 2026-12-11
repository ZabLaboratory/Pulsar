"""Concordia MVP tests: identity, epoch, frame store, eviction, gaps,
backpressure, TS/PES parsing, discontinuity handling. Stdlib unittest."""
import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from concordia.gateway import (AccessUnit, BoundedIngestQueue, SrtGateway,
                               TsPesParser)
from concordia.model import (AdmissionState, Discontinuity, FrameCursor, Gap,
                             MediaSample)
from concordia.store import ConcordiaStore

ESSENCE = {"video": {"codec": "h264", "width": 640, "height": 360, "fps": 30}}
ESSENCE_720 = {"video": {"codec": "h264", "width": 1280, "height": 720,
                         "fps": 30}}


class ConcordiaTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "concordia.db")
        self.store = ConcordiaStore(self.db)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _sample(self, ref, seq, media_us, payload=b"\x00\x00\x00\x01\x67x"):
        return MediaSample(ref.source_id, ref.epoch, media_us, seq, 33333,
                           ref.format_hash), payload

    def test_identity_stable_after_restart_and_transport_change(self):
        ref1 = self.store.register_source("cam-07", "srt-pts", ESSENCE,
                                          "srt://127.0.0.1:9000?mode=listener")
        s, payload = self._sample(ref1, 0, 0)
        self.store.put_sample(s, payload)
        self.store.close()
        # Process restart: new store object, other port AND other protocol.
        self.store = ConcordiaStore(self.db)
        ref2 = self.store.register_source("cam-07", "rtp-pts", ESSENCE,
                                          "rtp://127.0.0.1:5004")
        self.assertEqual(ref1.source_id, ref2.source_id)
        self.assertEqual(ref2.epoch, 0)
        got = self.store.get_sample(FrameCursor(ref1.source_id, 0, 0))
        self.assertIsNotNone(got)
        self.assertEqual(got[1], payload)
        self.assertEqual(got[0].payload_sha256,
                         hashlib.sha256(payload).hexdigest())

    def test_format_change_bumps_epoch_same_identity(self):
        ref1 = self.store.register_source("cam-07", "srt-pts", ESSENCE,
                                          "srt://127.0.0.1:9000")
        ref2 = self.store.register_source("cam-07", "srt-pts", ESSENCE_720,
                                          "srt://127.0.0.1:9000")
        self.assertEqual(ref1.source_id, ref2.source_id)
        self.assertEqual(ref2.epoch, 1)
        hist = self.store.epoch_history(ref1.source_id)
        self.assertEqual([h["reason"] for h in hist],
                         ["initial", "format_change"])

    def test_frame_store_cursor_range_and_duplicate_rejected(self):
        ref = self.store.register_source("cam-01", "srt-pts", ESSENCE, "srt://x")
        for seq in range(5):
            s, p = self._sample(ref, seq, seq * 33333, f"frame-{seq}".encode())
            self.store.put_sample(s, p)
        cur = FrameCursor(ref.source_id, 0, 33333)
        self.assertEqual(self.store.get_sample(cur)[1], b"frame-1")
        self.assertEqual(self.store.next_cursor(cur).media_time_us, 66666)
        rng = self.store.read_range(ref.source_id, 0, 33333, 99999)
        self.assertEqual([s.sequence for s, _ in rng], [1, 2, 3])
        s, p = self._sample(ref, 99, 33333)
        with self.assertRaises(ValueError):
            self.store.put_sample(s, p)

    def test_eviction_bounded_and_explicit(self):
        self.store.close()
        self.store = ConcordiaStore(self.db, max_frames_per_source=3)
        ref = self.store.register_source("cam-02", "srt-pts", ESSENCE, "srt://x")
        for seq in range(6):
            s, p = self._sample(ref, seq, seq * 33333, b"x" * 10)
            self.store.put_sample(s, p)
        self.assertEqual(self.store.count_samples(ref.source_id), 3)
        self.assertIsNone(self.store.get_sample(
            FrameCursor(ref.source_id, 0, 0)))          # evicted
        self.assertIsNotNone(self.store.get_sample(
            FrameCursor(ref.source_id, 0, 5 * 33333)))  # newest kept
        evictions = [g for g in self.store.gaps(ref.source_id)
                     if g.reason == "eviction"]
        self.assertEqual(len(evictions), 3)

    def test_gap_explicit_from_sequence_skip(self):
        ref = self.store.register_source("cam-03", "srt-pts", ESSENCE, "srt://x")
        for seq in (0, 1, 4, 5):  # sequences 2,3 missing
            s, p = self._sample(ref, seq, seq * 33333)
            self.store.put_sample(s, p)
        gaps = self.store.detect_sequence_gaps(ref.source_id, 0)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0].missing_count, 2)
        self.assertEqual(gaps[0].after_sequence, 1)

    def test_backpressure_drops_counted_not_silent(self):
        q = BoundedIngestQueue(maxsize=2)
        self.assertTrue(q.put("a"))
        self.assertTrue(q.put("b"))
        self.assertFalse(q.put("c"))
        self.assertFalse(q.put("d"))
        self.assertEqual(q.dropped, 2)

    def test_gateway_discontinuity_bumps_epoch_and_records_gap(self):
        gw = SrtGateway(self.store, "cam-04", ESSENCE)
        ref = gw._admit("srt://127.0.0.1:9001?mode=listener")
        state = {}
        base = 1_000_000
        for i in range(3):
            gw.ingest_au(ref, AccessUnit(base + i * 33333, b"au", 0x100), state)
        # Timestamp regression (sender restarted): new epoch, same identity.
        gw.ingest_au(ref, AccessUnit(base, b"au", 0x100), state)
        gw.ingest_au(ref, AccessUnit(base + 33333, b"au", 0x100), state)
        self.assertEqual(ref.epoch, 1)
        self.assertEqual(self.store.count_samples(ref.source_id, 0), 3)
        self.assertEqual(self.store.count_samples(ref.source_id, 1), 2)
        gaps = self.store.gaps(ref.source_id)
        self.assertEqual(gaps[0].reason,
                         Discontinuity.TIMESTAMP_REGRESSION.value)
        # Media time rebased per epoch: epoch 1 starts at 0 again.
        self.assertIsNotNone(self.store.get_sample(
            FrameCursor(ref.source_id, 1, 0)))

    def test_gateway_sequence_skip_gap(self):
        gw = SrtGateway(self.store, "cam-05", ESSENCE)
        ref = gw._admit("srt://127.0.0.1:9002?mode=listener")
        state = {}
        gw.ingest_au(ref, AccessUnit(0, b"au", 0x100), state)
        gw.ingest_au(ref, AccessUnit(4 * 33333, b"au", 0x100), state)
        gaps = self.store.gaps(ref.source_id)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0].missing_count, 3)
        self.assertEqual(gaps[0].reason, "sequence_skip")

    def test_admission_refuses_unknown_codec(self):
        gw = SrtGateway(self.store, "cam-06",
                        {"video": {"codec": "vp9", "width": 640,
                                   "height": 360, "fps": 30}})
        with self.assertRaises(ValueError):
            gw._admit("srt://127.0.0.1:9003?mode=listener")
        ref = self.store.get_by_name("cam-06")
        self.assertEqual(ref.admission_state, AdmissionState.REJECTED)


def _ts_packet(pid, payload, pusi, cc):
    hdr = bytes([0x47, (0x40 if pusi else 0) | (pid >> 8), pid & 0xFF,
                 0x10 | cc])
    pkt = hdr + payload
    return pkt + b"\xff" * (188 - len(pkt))


def _pes(pts_90k, data):
    b = bytes([0x20 | (((pts_90k >> 30) & 7) << 1) | 1,
               (pts_90k >> 22) & 0xFF,
               (((pts_90k >> 15) & 0x7F) << 1) | 1,
               (pts_90k >> 7) & 0xFF,
               ((pts_90k & 0x7F) << 1) | 1])
    return b"\x00\x00\x01\xe0\x00\x00\x80\x80\x05" + b + data


class TsParserTest(unittest.TestCase):
    def test_pes_pts_and_payload_reassembly(self):
        parser = TsPesParser()
        au1 = b"\x00\x00\x00\x01\x67" + b"A" * 300   # spans 2 TS packets
        stream = _ts_packet(0x100, _pes(90000, au1)[:184], True, 0)
        stream += _ts_packet(0x100, _pes(90000, au1)[184:], False, 1)
        stream += _ts_packet(0x100, _pes(93000, b"B" * 20), True, 2)
        aus = parser.feed(stream) + parser.flush()
        self.assertEqual(len(aus), 2)
        self.assertEqual(aus[0].pts_us, 1_000_000)
        self.assertTrue(aus[0].payload.startswith(au1[:50]))
        self.assertEqual(aus[1].pts_us, 93000 * 1_000_000 // 90000)


if __name__ == "__main__":
    unittest.main()
