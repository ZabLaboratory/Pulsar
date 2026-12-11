"""Concordia MVP tests: identity, epoch, frame store, eviction, gaps,
backpressure, TS/PES parsing, discontinuity handling. Stdlib unittest."""
import hashlib
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from concordia.gateway import (AccessUnit, BoundedIngestQueue, FfmpegGateway,
                               SrtGateway, TsPesParser)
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


class CompleteTest(unittest.TestCase):
    """Complete-version coverage: essences, migration, mux, relay,
    security validation, hardware refusal, audit."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = os.path.join(self.tmp.name, "concordia.db")
        self.store = ConcordiaStore(self.db)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_audio_and_video_same_media_time_one_identity(self):
        essence = {"video": {"codec": "h264", "width": 640, "height": 360,
                             "fps": 30},
                   "audio": {"codec": "aac", "sample_rate": 48000,
                             "channels": 2}}
        ref = self.store.register_source("cam-av", "rtmp-pts", essence,
                                         "rtmp://127.0.0.1:1935/live/cam-av")
        for essence_name in ("video", "audio"):
            s = MediaSample(ref.source_id, 0, 0, 0, 33333, ref.format_hash,
                            essence=essence_name)
            self.store.put_sample(s, essence_name.encode())
        self.assertEqual(self.store.count_samples(ref.source_id), 2)
        self.assertEqual(self.store.get_sample(
            FrameCursor(ref.source_id, 0, 0, "audio"))[1], b"audio")
        self.assertEqual(self.store.audit(ref.source_id)
                         ["unexplained_holes"], 0)

    def test_mvp_schema_migration_preserves_samples(self):
        import sqlite3
        self.store.close()
        os.remove(self.db)
        db = sqlite3.connect(self.db)
        db.executescript("""
        CREATE TABLE sources (source_id TEXT PRIMARY KEY,
          logical_name TEXT UNIQUE NOT NULL, epoch INTEGER NOT NULL,
          clock_domain TEXT NOT NULL, format_hash TEXT NOT NULL,
          essence_set TEXT NOT NULL, transport TEXT NOT NULL,
          redundant_legs TEXT NOT NULL DEFAULT '[]',
          admission_state TEXT NOT NULL, health TEXT NOT NULL,
          jitter_us REAL, last_seen_wall_us INTEGER,
          evicted_up_to_media_time_us INTEGER,
          created_wall_us INTEGER NOT NULL, updated_wall_us INTEGER NOT NULL);
        CREATE TABLE epochs (source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
          reason TEXT NOT NULL, format_hash TEXT NOT NULL,
          started_wall_us INTEGER NOT NULL,
          PRIMARY KEY (source_id, epoch));
        CREATE TABLE samples (source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
          media_time_us INTEGER NOT NULL, sequence INTEGER NOT NULL,
          duration_us INTEGER NOT NULL, format_hash TEXT NOT NULL,
          discontinuity TEXT NOT NULL, payload BLOB NOT NULL,
          payload_sha256 TEXT NOT NULL, arrival_wall_us INTEGER NOT NULL,
          PRIMARY KEY (source_id, epoch, media_time_us));
        CREATE TABLE gaps (id INTEGER PRIMARY KEY AUTOINCREMENT,
          source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
          after_sequence INTEGER NOT NULL, missing_count INTEGER NOT NULL,
          media_time_us INTEGER NOT NULL, reason TEXT NOT NULL);
        INSERT INTO sources VALUES ('sid1','cam-old',0,'rtmp-pts','fh',
          '{"video":{"codec":"h264"}}','rtmp://x','[]','admitted','ok',
          NULL,0,NULL,0,0);
        INSERT INTO epochs VALUES ('sid1',0,'initial','fh',0);
        """)
        payload = b"old-frame"
        db.execute("INSERT INTO samples VALUES (?,?,?,?,?,?,?,?,?,?)",
                   ("sid1", 0, 0, 0, 33333, "fh", "none", payload,
                    hashlib.sha256(payload).hexdigest(), 0))
        db.commit(); db.close()
        self.store = ConcordiaStore(self.db)  # migrates in place
        got = self.store.get_sample(FrameCursor("sid1", 0, 0, "video"))
        self.assertEqual(got[1], payload)
        self.assertEqual(self.store.get_by_name("cam-old").source_id, "sid1")

    def test_ts_mux_roundtrip_through_parser(self):
        from concordia.tsmux import TsMuxer
        mux = TsMuxer(with_audio=True)
        payload = b"\x00\x00\x00\x01\x67" + b"A" * 500
        data = mux.pat_pmt() + mux.mux_sample("video", 1_000_000, None,
                                              payload)
        data += mux.mux_sample("audio", 1_000_000, None,
                               b"\xff\xf1" + b"B" * 100)
        parser = TsPesParser()
        aus = parser.feed(data) + parser.flush()
        self.assertTrue(any(a.essence == "video"
                            and a.payload.startswith(payload[:50])
                            for a in aus))

    def test_relay_egress_reads_frame_store(self):
        import socket
        import time as _time
        from concordia.relay import RelayEgress
        ref = self.store.register_source("cam-relay", "rtmp-pts", ESSENCE,
                                         "rtmp://127.0.0.1:1935/live/x")
        for seq in range(10):
            s = MediaSample(ref.source_id, 0, seq * 33333, seq, 33333,
                            ref.format_hash,
                            arrival_wall_us=int(_time.monotonic() * 1e6))
            self.store.put_sample(s, b"\x00\x00\x00\x01\x67" + b"V" * 200)
        self.store.close()
        egress = RelayEgress(self.db, "cam-relay", 12199,
                             jitter_buffer_ms=0, start_at="beginning")
        egress.start()
        try:
            conn = socket.create_connection(("127.0.0.1", 12199), timeout=5)
            conn.settimeout(3)
            data = b""
            try:
                while len(data) < 188 * 20:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
            except socket.timeout:
                pass
            conn.close()
        finally:
            egress.stop()
            self.store = ConcordiaStore(self.db)
        self.assertEqual(data[0], 0x47)
        self.assertGreaterEqual(egress.stats["forwarded_video"], 10)

    def test_relay_egress_multi_client_same_timeline(self):
        # Primaire + standby alimentés par la même source Concordia :
        # deux clients concurrents, mêmes PTS, jonction du retardataire
        # sur keyframe, horloge de playout partagée.
        import socket
        import threading
        import time as _time
        from concordia.relay import RelayEgress
        ref = self.store.register_source("cam-multi", "rtmp-pts",
                                         dict(ESSENCE, audio={
                                             "codec": "aac",
                                             "sample_rate": 48000,
                                             "channels": 2}),
                                         "rtmp://127.0.0.1:1935/live/x")
        self.store.close()
        egress = RelayEgress(self.db, "cam-multi", 12198,
                             jitter_buffer_ms=50,
                             start_at="live-keyframe", max_clients=2)
        egress.start()
        received = {}

        def client(name, delay):
            _time.sleep(delay)
            conn = socket.create_connection(("127.0.0.1", 12198), timeout=5)
            conn.settimeout(4)
            data = b""
            try:
                while True:
                    chunk = conn.recv(65536)
                    if not chunk:
                        break
                    data += chunk
            except (socket.timeout, OSError):
                pass
            conn.close()
            received[name] = data

        threads = [threading.Thread(target=client, args=("primary", 0)),
                   threading.Thread(target=client, args=("standby", 0.45))]
        for t in threads:
            t.start()
        _time.sleep(0.2)  # les deux clients attendent la source
        writer = ConcordiaStore(self.db)
        t0 = _time.monotonic()
        for seq in range(45):  # 1,5 s à 30 fps, keyframe toutes les 15
            media_us = seq * 33333
            key = seq % 15 == 0
            payload = (b"\x00\x00\x00\x01\x67" if key
                       else b"\x00\x00\x00\x01\x41") + b"V" * 200
            writer.put_sample(MediaSample(
                ref.source_id, 0, media_us, seq, 33333, ref.format_hash,
                arrival_wall_us=int(_time.monotonic() * 1e6)), payload)
            writer.put_sample(MediaSample(
                ref.source_id, 0, media_us, seq, 21333, ref.format_hash,
                arrival_wall_us=int(_time.monotonic() * 1e6),
                essence="audio"), b"\xff\xf1" + b"A" * 100)
            target = t0 + (seq + 1) / 30.0
            _time.sleep(max(0, target - _time.monotonic()))
        writer.close()
        for t in threads:
            t.join(timeout=10)
        egress.stop()
        self.store = ConcordiaStore(self.db)
        self.assertEqual(egress.stats["clients"], 2)
        self.assertEqual(egress.stats["clients_peak"], 2)

        def pts_of(data, essence):
            parser = TsPesParser()
            aus = parser.feed(data) + parser.flush()
            return [a.pts_us for a in aus if a.essence == essence]

        v_primary = pts_of(received["primary"], "video")
        v_standby = pts_of(received["standby"], "video")
        a_primary = pts_of(received["primary"], "audio")
        a_standby = pts_of(received["standby"], "audio")
        self.assertGreaterEqual(len(v_primary), 40)
        self.assertGreaterEqual(len(v_standby), 20)
        # Même identité, mêmes frames/timestamps : les PTS standby sont
        # un sous-ensemble exact des PTS primaire, audio compris.
        self.assertTrue(set(v_standby) <= set(v_primary))
        self.assertTrue(set(a_standby) <= set(a_primary))
        # Jonction standby sur frontière de GOP (keyframe toutes les 15).
        # (quantification PTS 90 kHz : tolérance 100 µs)
        r = v_standby[0] % (15 * 33333)
        self.assertLess(min(r, 15 * 33333 - r), 100)
        detail = egress.summary()["clients_detail"]
        self.assertEqual(len(detail), 2)
        self.assertGreater(detail[1]["join_dropped"], 0)

    def test_relay_egress_max_clients_refused(self):
        import socket
        import time as _time
        from concordia.relay import RelayEgress
        ref = self.store.register_source("cam-cap", "rtmp-pts", ESSENCE,
                                         "rtmp://127.0.0.1:1935/live/x")
        self.store.close()
        egress = RelayEgress(self.db, "cam-cap", 12197,
                             jitter_buffer_ms=0, max_clients=1)
        egress.start()
        try:
            c1 = socket.create_connection(("127.0.0.1", 12197), timeout=5)
            _time.sleep(0.3)
            c2 = socket.create_connection(("127.0.0.1", 12197), timeout=5)
            c2.settimeout(2)
            refused = c2.recv(188) == b""  # fermé par le serveur
            c1.close(); c2.close()
        finally:
            egress.stop()
            self.store = ConcordiaStore(self.db)
        self.assertTrue(refused)
        self.assertEqual(egress.stats["clients_refused"], 1)

    def test_security_validation(self):
        from concordia.gateway import validate_bind, validate_port
        from concordia.model import validate_logical_name
        for bad in ("../etc", "a/b", "a b", "", "-x", "x" * 65):
            with self.assertRaises(ValueError):
                validate_logical_name(bad)
        with self.assertRaises(ValueError):
            validate_bind("0.0.0.0", allow_remote=False)
        with self.assertRaises(ValueError):
            validate_bind("example.com", allow_remote=True)
        self.assertEqual(validate_bind("127.0.0.1", False), "127.0.0.1")
        with self.assertRaises(ValueError):
            validate_port(0)
        with self.assertRaises(ValueError):
            validate_port(70000)
        gw = FfmpegGateway(self.store, "cam-sec",
                           {"video": {"codec": "h264", "width": 99999,
                                      "height": 360, "fps": 30}})
        with self.assertRaises(ValueError):
            gw._admit("rtmp://127.0.0.1:1935/live/cam-sec")

    def test_hardware_interfaces_refuse_explicitly(self):
        from concordia.interfaces import (DESCRIPTORS, HardwareUnavailable,
                                          NdiGateway, PtpClock, SdiGateway,
                                          St2110Gateway)
        for cls in (SdiGateway, NdiGateway, St2110Gateway, PtpClock):
            with self.assertRaises(HardwareUnavailable):
                cls()
        implemented = [n for n, d in DESCRIPTORS.items() if d.implemented]
        self.assertEqual(sorted(implemented), ["rtmp", "srt"])
        for d in DESCRIPTORS.values():
            if not d.implemented:
                self.assertTrue(d.requirements)

    def test_duplicate_pts_drop_counted_ingest_continues(self):
        gw = SrtGateway(self.store, "cam-dup", ESSENCE)
        ref = gw._admit("srt://127.0.0.1:9004?mode=listener")
        state = {}
        gw.ingest_au(ref, AccessUnit(1_000_000, b"au", 0x100), state)
        gw.ingest_au(ref, AccessUnit(1_033_333, b"au", 0x100), state)
        # Same PTS again but after a later one: regression -> epoch.
        # Duplicate exact media_time within epoch via sequence path:
        gw2_state = {}
        # Fresh state rebases to media_time 0 in same epoch: duplicate
        # cursor -> counted drop, ingest does not crash.
        gw.ingest_au(ref, AccessUnit(2_000_000, b"au", 0x100), gw2_state)
        self.assertEqual(gw.stats.stored, 2)
        self.assertEqual(gw.stats.dropped_duplicate, 1)

    def test_audit_detects_unexplained_hole(self):
        ref = self.store.register_source("cam-audit", "srt-pts", ESSENCE,
                                         "srt://x")
        for seq in (0, 1, 4):
            s = MediaSample(ref.source_id, 0, seq * 33333, seq, 33333,
                            ref.format_hash)
            self.store.put_sample(s, b"x")
        audit = self.store.audit(ref.source_id)
        self.assertEqual(audit["unexplained_holes"], 2)
        self.store.record_gap(Gap(ref.source_id, 0, 1, 2, 66666,
                                  "sequence_skip"))
        self.assertEqual(self.store.audit(ref.source_id)
                         ["unexplained_holes"], 0)


class HardeningTest(unittest.TestCase):
    def test_forward_jump_is_gap_not_epoch_storm(self):
        tmp = tempfile.TemporaryDirectory()
        store = ConcordiaStore(os.path.join(tmp.name, "c.db"))
        try:
            gw = SrtGateway(store, "cam-jump", ESSENCE)
            ref = gw._admit("srt://127.0.0.1:9005?mode=listener")
            state = {}
            gw.ingest_au(ref, AccessUnit(1_000_000, b"au", 0x100), state)
            # 2 s forward jump (loss): explicit gap, same epoch.
            gw.ingest_au(ref, AccessUnit(3_000_000, b"au", 0x100), state)
            self.assertEqual(ref.epoch, 0)
            gaps = store.gaps(ref.source_id)
            self.assertEqual(gaps[0].reason, "sequence_skip")
            self.assertGreater(gaps[0].missing_count, 50)
            # 60 s jump: non-reconcilable, epoch bumps.
            gw.ingest_au(ref, AccessUnit(63_000_000, b"au", 0x100), state)
            self.assertEqual(ref.epoch, 1)
        finally:
            store.close()
            tmp.cleanup()
