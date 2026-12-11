"""Software PTP + ST 2110-20 tests. No UDP here (the VM blocks it):
wire-format roundtrips, servo math on synthetic timestamps, packet
loss accounting, Concordia store ingestion. Network proof is
scripts/prove_ptp2110.py on a UDP-capable host (VPS), reported in
docs/trinity/concordia-ptp2110-soft.md."""
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from concordia.ptp_soft import (FLAG_TWO_STEP, MSG_ANNOUNCE,
                                MSG_DELAY_RESP, MSG_FOLLOW_UP, MSG_SYNC,
                                PtpSlave, VirtualClock, build_ptp,
                                clock_identity_from_mac,
                                format_clock_id, parse_ptp,
                                parse_ptp4l_log)
from concordia.st2110 import (St2110Receiver, VideoFormat, build_sdp,
                              frame_index_of, make_test_frame,
                              packetize_frame, parse_rtp,
                              ptp_ns_to_rtp_ts, register_st2110_source,
                              rtp_ts_to_ptp_ns_near,
                              store_received_frame, unpack_pgroups,
                              pack_pgroups)
from concordia.store import ConcordiaStore

PID = clock_identity_from_mac(bytes.fromhex("001122334455")) + b"\x00\x01"


class PtpWireTest(unittest.TestCase):
    def test_sync_follow_up_roundtrip(self):
        m = parse_ptp(build_ptp(MSG_SYNC, 127, PID, 42,
                                log_interval=-3, flags=FLAG_TWO_STEP))
        self.assertEqual((m.domain, m.sequence_id), (127, 42))
        self.assertTrue(m.two_step)
        m = parse_ptp(build_ptp(MSG_FOLLOW_UP, 127, PID, 42,
                                origin_ns=1_234_567_890_123_456_789))
        self.assertEqual(m.origin_ns, 1_234_567_890_123_456_789)

    def test_announce_roundtrip(self):
        m = parse_ptp(build_ptp(MSG_ANNOUNCE, 127, PID, 1,
                                gm_identity=PID[:8], priority1=10,
                                priority2=20, clock_class=248))
        self.assertEqual((m.priority1, m.priority2, m.clock_class),
                         (10, 20, 248))
        self.assertEqual(format_clock_id(m.gm_identity),
                         "00.11.22.ff.fe.33.44.55")
        self.assertEqual(m.steps_removed, 0)

    def test_delay_resp_roundtrip(self):
        req = b"\x01" * 10
        m = parse_ptp(build_ptp(MSG_DELAY_RESP, 127, PID, 7,
                                origin_ns=999, requesting_port_id=req))
        self.assertEqual(m.requesting_port_id, req)
        self.assertEqual(m.origin_ns, 999)

    def test_rejects_garbage(self):
        with self.assertRaises(ValueError):
            parse_ptp(b"\x00" * 10)
        with self.assertRaises(ValueError):
            parse_ptp(bytes([0, 1]) + b"\x00" * 40)  # version 1

    def test_ptp4l_log_parse(self):
        log = "\n".join(
            f"ptp4l[{i}.0]: master offset {i * 10 - 100} s2 "
            f"freq {i:+d} path delay {5000 + i}" for i in range(10))
        stats = parse_ptp4l_log(log)
        self.assertEqual(stats["offset_ns"]["n"], 10)
        self.assertEqual(stats["first_offset_ns"], -100)
        self.assertEqual(stats["path_delay_ns"]["min"], 5000)


class ServoTest(unittest.TestCase):
    def test_virtual_clock_injected_offset_and_step(self):
        vc = VirtualClock(initial_offset_ns=50_000_000,
                          initial_skew_ppm=0)
        offset_ms = (vc.now_ns() - time.time_ns()) / 1e6
        self.assertAlmostEqual(offset_ms, 50.0, delta=2.0)
        vc.step_ns(-50_000_000)
        self.assertAlmostEqual((vc.now_ns() - time.time_ns()) / 1e6,
                               0.0, delta=2.0)
        self.assertEqual(vc.steps, 1)

    def test_servo_math_synthetic(self):
        # Slave clock +10 ms vs master, symmetric 100 us path:
        # t1=0 (GM), t2=10ms+100us (slave rx), t3=20ms (slave tx),
        # t4=10ms+100us (GM rx). Offset must measure +10 ms, delay
        # 100 us, and the servo must step the virtual clock by -10 ms.
        clock = VirtualClock(initial_offset_ns=10_000_000)
        slave = PtpSlave("127.0.0.1", domain=127, clock=clock)
        slave._servo(t1=0, t2=10_100_000, t3=20_000_000,
                     t4=10_100_000)
        sample = slave.stats.samples[-1]
        self.assertEqual(sample.offset_ns, 10_000_000)
        self.assertEqual(sample.mean_path_delay_ns, 100_000)
        self.assertTrue(sample.stepped)
        self.assertAlmostEqual((clock.now_ns() - time.time_ns()) / 1e6,
                               0.0, delta=2.0)


class St2110WireTest(unittest.TestCase):
    def setUp(self):
        self.fmt = VideoFormat()  # 320x240@25, 10-bit 4:2:2

    def test_format_math(self):
        self.assertEqual(self.fmt.line_bytes, 800)
        self.assertEqual(self.fmt.frame_bytes, 192_000)
        self.assertAlmostEqual(self.fmt.payload_bitrate_bps, 38.4e6)

    def test_pgroup_packing_roundtrip(self):
        samples = [0, 1023, 512, 1, 341, 682, 100, 900]
        self.assertEqual(
            unpack_pgroups(pack_pgroups(samples, 10), 10), samples)
        self.assertEqual(
            unpack_pgroups(pack_pgroups([0, 255, 128, 7], 8), 8),
            [0, 255, 128, 7])

    def test_frame_index_in_band(self):
        for idx in (0, 1, 249, 70000):
            self.assertEqual(
                frame_index_of(self.fmt,
                               make_test_frame(self.fmt, idx)), idx)

    def test_packetize_reassemble_byte_exact(self):
        rx = St2110Receiver(self.fmt)
        frame = make_test_frame(self.fmt, 3)
        ts = ptp_ns_to_rtp_ts(1_700_000_000_000_000_000)
        pkts = packetize_frame(self.fmt, frame, ts, 1000, 0x21100001)
        self.assertEqual(len(pkts), 240)
        self.assertEqual(len(pkts[0]), 12 + 2 + 6 + 800)
        result = None
        for p in pkts:
            result = rx.feed(p, 1_700_000_000_000_000_000) or result
        self.assertTrue(result.complete)
        self.assertTrue(result.byte_exact)
        self.assertEqual(result.frame_index, 3)
        self.assertEqual(rx.stats.summary()["packets_lost_seq"], 0)

    def test_loss_accounting(self):
        rx = St2110Receiver(self.fmt)
        frame = make_test_frame(self.fmt, 7)
        pkts = packetize_frame(self.fmt, frame, 12345, 0, 1)
        result = None
        for i, p in enumerate(pkts):
            if i == 10:
                continue  # one packet lost on the wire
            result = rx.feed(p, time.time_ns()) or result
        self.assertFalse(result.complete)
        self.assertEqual(result.lines_received, 239)
        self.assertEqual(rx.stats.packets_lost_seq, 1)
        self.assertEqual(rx.stats.frames_incomplete, 1)

    def test_rtp_ts_ptp_epoch_roundtrip(self):
        for ns in (0, 1_700_000_000_123_456_789,
                   1_767_225_600_000_000_000):
            ts = ptp_ns_to_rtp_ts(ns)
            back = rtp_ts_to_ptp_ns_near(ts, ns)
            # 90 kHz quantization: within one tick (11.1 us)
            self.assertLessEqual(abs(back - ns), 11_112)

    def test_sdp_fields(self):
        sdp = build_sdp(self.fmt, "10.211.0.2", 5004, domain=127)
        for token in ("sampling=YCbCr-4:2:2", "width=320",
                      "height=240", "exactframerate=25/1", "depth=10",
                      "SSN=ST2110-20:2017", "a=ts-refclk:ptp=",
                      "a=mediaclk:direct=0"):
            self.assertIn(token, sdp)

    def test_parse_rtp_rejects_short(self):
        with self.assertRaises(ValueError):
            parse_rtp(b"\x80\x60\x00\x01")


class ConcordiaIngestTest(unittest.TestCase):
    def test_store_frames_ptp_soft_label_audit(self):
        fmt = VideoFormat()
        with tempfile.TemporaryDirectory() as td:
            store = ConcordiaStore(f"{td}/c.db")
            ref = register_st2110_source(store, "st2110-soft-01", fmt,
                                         domain=127)
            self.assertEqual(ref.clock_domain, "ptp-soft:127")
            rx = St2110Receiver(fmt)
            base_ns = 1_700_000_000_000_000_000
            for i in range(3):
                ptp_ns = base_ns + i * 40_000_000
                pkts = packetize_frame(
                    fmt, make_test_frame(fmt, i),
                    ptp_ns_to_rtp_ts(ptp_ns), i * 240, 0x21100001)
                result = None
                for p in pkts:
                    result = rx.feed(p, ptp_ns + 5_000_000) or result
                store_received_frame(store, ref, fmt, result)
            audit = store.audit(ref.source_id)
            self.assertEqual(audit["unexplained_holes"], 0)
            self.assertEqual(store.count_samples(ref.source_id), 3)
            # media_time is PTP epoch microseconds
            rows = store.read_range(ref.source_id, 0, 0, 2**62)
            self.assertEqual(rows[0][0].media_time_us, base_ns // 1000)
            self.assertEqual(rows[1][0].media_time_us
                             - rows[0][0].media_time_us, 40_000)
            store.close()


if __name__ == "__main__":
    unittest.main()


class SegmentationTest(unittest.TestCase):
    def test_640_line_split_no_ip_fragment(self):
        fmt = VideoFormat(width=640, height=360)
        self.assertEqual(fmt.line_bytes, 1600)
        pkts = packetize_frame(fmt, make_test_frame(fmt, 5), 999, 0, 1)
        self.assertEqual(len(pkts), 720)  # 2 segments per line
        self.assertLessEqual(max(len(p) for p in pkts), 1220)
        rx = St2110Receiver(fmt)
        result = None
        for p in pkts:
            result = rx.feed(p, time.time_ns()) or result
        self.assertTrue(result.complete)
        self.assertTrue(result.byte_exact)


class HardeningTest(unittest.TestCase):
    """Security-review regressions (integration max, 2026-12-11)."""

    def test_ptp_rejects_short_length_and_bad_nsec(self):
        from concordia.ptp_soft import MSG_SYNC, build_ptp, parse_ptp
        pkt = bytearray(build_ptp(MSG_SYNC, 127, b"\x00" * 10, 1))
        pkt[2:4] = (20).to_bytes(2, "big")  # length < header
        with self.assertRaises(ValueError):
            parse_ptp(bytes(pkt))
        pkt = bytearray(build_ptp(MSG_SYNC, 127, b"\x00" * 10, 1))
        pkt[40:44] = (1_000_000_000).to_bytes(4, "big")  # nsec == 1e9
        with self.assertRaises(ValueError):
            parse_ptp(bytes(pkt))

    def test_receiver_bounds_assemblies_and_ssrc(self):
        fmt = VideoFormat(width=64, height=16)
        rx = St2110Receiver(fmt, expected_ssrc=7)
        frame = make_test_frame(fmt, 0)
        # Foreign SSRC ignored entirely.
        for p in packetize_frame(fmt, frame, 1000, 0, 9):
            self.assertIsNone(rx.feed(p, time.time_ns()))
        self.assertEqual(rx.stats.packets_received, 0)
        # Many marker-less assemblies: retained count stays bounded,
        # evicted ones are counted incomplete, memory cannot grow.
        for i in range(40):
            pkts = packetize_frame(fmt, frame, 2000 + i * 3600, i, 7)
            rx.feed(pkts[0], time.time_ns())  # first packet, no marker
        self.assertLessEqual(len(rx._frames), rx.MAX_ASSEMBLIES)
        self.assertGreaterEqual(rx.stats.frames_incomplete, 32)

    def test_duplicate_segments_do_not_fake_completeness(self):
        fmt = VideoFormat(width=64, height=16)
        rx = St2110Receiver(fmt)
        pkts = packetize_frame(fmt, make_test_frame(fmt, 3), 5000, 0, 1)
        # Feed first half twice, then the marker packet: byte-count
        # accounting would call this complete; coverage must not.
        half = pkts[:len(pkts) // 2]
        for p in half + half:
            rx.feed(p, time.time_ns())
        result = rx.feed(pkts[-1], time.time_ns())
        self.assertIsNotNone(result)
        self.assertFalse(result.complete)
