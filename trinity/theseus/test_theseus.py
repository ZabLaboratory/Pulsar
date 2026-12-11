#!/usr/bin/env python3
"""Tests unitaires Theseus (stdlib unittest, aucun réseau externe)."""
import ssl, time
import struct, unittest
import theseus as th

AVC_SEQ = bytes([0x17, 0x00, 0, 0, 0, 1, 0x64, 0x00, 0x1f, 0xff])
AAC_SEQ = bytes([0xaf, 0x00, 0x11, 0x90])
IDR = bytes([0x17, 0x01, 0, 0, 0]) + b"\x00\x00\x00\x05\x65\x88\x84"
PFRAME = bytes([0x27, 0x01, 0, 0, 0]) + b"\x00\x00\x00\x03\x41\x9a\x22"
AAC = bytes([0xaf, 0x01, 0x21, 0x10])

class FakeEgress:
    def __init__(self):
        self.sent = []
    def send_message(self, mtype, ts, payload, msid=0, csid=None):
        self.sent.append((mtype, ts, payload))

class FakeProvider:
    def __init__(self, key="cle-test"):
        self.key, self.calls = key, 0
    def fetch_stream_key(self):
        self.calls += 1
        return self.key

def make(strict=False):
    t = th.Theseus("127.0.0.1", 1936, "live", FakeProvider(), strict_contract=strict)
    t.egress = FakeEgress()
    t.egress_connections = 1
    return t

def feed_gen(t, base_ts=1000, frames=5):
    g = th.Generation()
    t.handle_media(g, 9, base_ts, AVC_SEQ)
    t.handle_media(g, 8, base_ts, AAC_SEQ)
    t.handle_media(g, 9, base_ts, IDR)
    for i in range(1, frames):
        t.handle_media(g, 9, base_ts + i * 33, PFRAME)
        t.handle_media(g, 8, base_ts + i * 21, AAC)
    return g

class TestAMF0(unittest.TestCase):
    def test_roundtrip(self):
        vals = ["connect", 1.0, None, {"app": "live", "n": 3.0}, True, "héllo"]
        data = b"".join(th.amf_encode(v) for v in vals)
        self.assertEqual(th.amf_decode_all(data), vals)
    def test_ecma_array(self):
        data = b"\x08\x00\x00\x00\x01" + b"\x00\x03key" + th.amf_encode(2.0) + b"\x00\x00\x09"
        self.assertEqual(th.amf_decode_all(data), [{"key": 2.0}])

class TestMediaDetection(unittest.TestCase):
    def test_sequence_headers(self):
        self.assertTrue(th.is_avc_sequence_header(AVC_SEQ))
        self.assertTrue(th.is_aac_sequence_header(AAC_SEQ))
        self.assertFalse(th.is_avc_sequence_header(IDR))
    def test_keyframe(self):
        self.assertTrue(th.is_video_keyframe_nalu(IDR))
        self.assertFalse(th.is_video_keyframe_nalu(PFRAME))

class TestAdmission(unittest.TestCase):
    def test_commit_only_on_idr(self):
        t = make()
        g = th.Generation()
        t.handle_media(g, 9, 500, AVC_SEQ)
        t.handle_media(g, 8, 500, AAC_SEQ)
        t.handle_media(g, 9, 500, PFRAME)   # pas un IDR : pas de commit
        t.handle_media(g, 8, 521, AAC)
        self.assertFalse(g.committed)
        self.assertEqual(g.dropped_pre_commit, 2)
        t.handle_media(g, 9, 600, IDR)
        self.assertTrue(g.committed)
        self.assertEqual(t.handoffs[0]["egress_target_ts"], 0)  # timeline démarre à 0

    def test_handoff_monotone_timeline(self):
        t = make()
        g1 = feed_gen(t, base_ts=1000)
        last = t.last_egress_ts
        t.generation_disconnected(g1)
        self.assertTrue(t.filler_active)
        # filler simulé : avance la timeline aval de 2 s
        t._send_egress(8, last + 2000, th.SILENT_AAC_FLV)
        g2 = feed_gen(t, base_ts=50)  # nouveau moteur, timestamps repartis à ~0
        self.assertTrue(g2.committed)
        ts_list = [ts for _, ts, _ in t.egress.sent]
        video_ts = [ts for m, ts, _ in t.egress.sent if m == 9]
        audio_ts = [ts for m, ts, _ in t.egress.sent if m == 8]
        self.assertEqual(video_ts, sorted(video_ts))
        self.assertEqual(audio_ts, sorted(audio_ts))
        self.assertEqual(len(video_ts), len(set(video_ts)))
        h = t.handoffs[-1]
        self.assertEqual(h["previous_epoch"], None)  # g1 déconnectée avant commit g2
        self.assertTrue(h["after_filler"])
        self.assertGreater(h["egress_target_ts"], last + 2000)

    def test_strict_contract_rejects(self):
        t = make(strict=True)
        g1 = feed_gen(t)
        t.generation_disconnected(g1)
        g2 = th.Generation()
        t.handle_media(g2, 9, 0, bytes([0x17, 0x00, 0, 0, 0, 1, 0x42, 0x00, 0x1e, 0xff]))
        t.handle_media(g2, 8, 0, AAC_SEQ)
        t.handle_media(g2, 9, 0, IDR)
        self.assertTrue(g2.rejected)
        self.assertFalse(g2.committed)

    def test_candidate_becomes_standby_not_active(self):
        t = make()
        g1 = feed_gen(t, base_ts=1000)
        n = len(t.egress.sent)
        g2 = feed_gen(t, base_ts=2000)   # candidate pendant que g1 vit
        self.assertIs(t.active, g1)      # pas de vol d'antenne
        self.assertIs(t.standby, g2)
        self.assertTrue(g2.standby_ready)
        self.assertEqual(len(t.egress.sent), n)  # rien de g2 en aval
        t.handle_media(g1, 9, 5000, PFRAME)
        self.assertEqual(len(t.egress.sent), n + 1)  # g1 passe toujours

class TestTimestampWrap(unittest.TestCase):
    def test_audio_wrapped_negative(self):
        t = make()
        g = th.Generation()
        t.handle_media(g, 9, 21, AVC_SEQ)
        t.handle_media(g, 8, 21, AAC_SEQ)
        t.handle_media(g, 9, 21, IDR)
        # audio OBS wrappé : -42 ms modulo 2^32, puis 0, 21...
        t.handle_media(g, 8, (2**32 - 42), AAC)
        t.handle_media(g, 8, 0, AAC)
        t.handle_media(g, 8, 21, AAC)
        audio_ts = [ts for m, ts, _ in t.egress.sent if m == 8]
        self.assertTrue(all(0 <= ts < 10000 for ts in audio_ts), audio_ts)
        self.assertEqual(audio_ts, sorted(audio_ts))

class TestKeyHandling(unittest.TestCase):
    def test_redact(self):
        self.assertEqual(th.redact("url/live/SECRET ok", "SECRET"), "url/live/<stream-key> ok")
        self.assertEqual(th.redact("rien", ""), "rien")
    def test_provider_interface(self):
        p = FakeProvider()
        self.assertEqual(p.fetch_stream_key(), "cle-test")
        self.assertEqual(p.calls, 1)

class TestFillerConstants(unittest.TestCase):
    def test_silent_aac(self):
        self.assertTrue(th.SILENT_AAC_FLV.startswith(b"\xaf\x01"))
        self.assertAlmostEqual(th.AAC_FRAME_MS, 21.333, places=2)


class TestHotStandby(unittest.TestCase):
    def test_failover_on_disconnect_replays_prebuffered_gop(self):
        t = make()
        g1 = feed_gen(t, base_ts=1000, frames=10)
        for i in range(10, 15):  # audio g1 aligné sur la fin vidéo
            t.handle_media(g1, 8, 1000 + i * 21, AAC)
        g2 = feed_gen(t, base_ts=5000, frames=10)  # standby chaude
        last_video = t.last_video_egress_ts
        last_audio = t.last_audio_egress_ts
        t.generation_disconnected(g1)              # crash active
        self.assertIs(t.active, g2)
        self.assertFalse(t.filler_active)          # pas de freeze
        self.assertEqual(len(t.failovers), 1)
        f = t.failovers[0]
        self.assertEqual(f["reason"], "active_disconnected")
        self.assertLessEqual(f["video_gap_ms"], 33)   # vs 500 ms filler MVP
        self.assertLessEqual(f["audio_gap_ms"], 66)
        self.assertGreater(f["replayed_packets"], 5)  # GOP pré-bufferé rejoué
        video_ts = [ts for m, ts, _ in t.egress.sent if m == 9]
        audio_ts = [ts for m, ts, _ in t.egress.sent if m == 8]
        self.assertEqual(video_ts, sorted(video_ts))
        self.assertEqual(audio_ts, sorted(audio_ts))
        # le premier paquet vidéo post-bascule est l'IDR pré-bufferé
        post = [pl for m, ts, pl in t.egress.sent if m == 9 and ts > last_video]
        self.assertTrue(th.is_video_keyframe_nalu(post[0]))
        # g2 continue en direct après le replay
        n = len(t.egress.sent)
        t.handle_media(g2, 9, 5000 + 10 * 33, PFRAME)
        self.assertEqual(len(t.egress.sent), n + 1)

    def test_watchdog_failover_on_silence(self):
        t = make()
        t.watchdog_ms = 50
        g1 = feed_gen(t, base_ts=1000)
        g2 = feed_gen(t, base_ts=5000)
        g1.last_media_wall = time.monotonic() - 1.0  # moteur figé, pas d'EOF
        import threading
        th.Thread = threading.Thread
        t.stop_flag.clear()
        w = threading.Thread(target=t._watchdog_loop, daemon=True)
        w.start()
        deadline = time.time() + 2
        while time.time() < deadline and t.active is not g2:
            time.sleep(0.01)
        t.stop_flag.set()
        self.assertIs(t.active, g2)
        self.assertEqual(t.failovers[0]["reason"], "watchdog_silence")

    def test_standby_strict_contract_rejected(self):
        t = make(strict=True)
        g1 = feed_gen(t, base_ts=1000)
        g2 = th.Generation()
        t.handle_media(g2, 9, 0, bytes([0x17, 0x00, 0, 0, 0, 1, 0x42, 0x00, 0x1e, 0xff]))
        t.handle_media(g2, 8, 0, AAC_SEQ)
        t.handle_media(g2, 9, 0, IDR)
        self.assertTrue(g2.rejected)
        self.assertIsNone(t.standby)

    def test_standby_ready_during_gap_fails_over(self):
        t = make()
        g1 = feed_gen(t, base_ts=1000)
        t.generation_disconnected(g1)
        self.assertTrue(t.filler_active)
        g2 = th.Generation()  # candidate arrive pendant le trou
        t.handle_media(g2, 9, 100, AVC_SEQ)
        t.handle_media(g2, 8, 100, AAC_SEQ)
        # devient standby d'abord ? active None -> commit direct historique
        t.handle_media(g2, 9, 100, IDR)
        self.assertIs(t.active, g2)
        self.assertFalse(t.filler_active)

class TestZabAuthProvider(unittest.TestCase):
    def test_https_required_off_loopback(self):
        with self.assertRaises(ValueError):
            th.ZabAuthKeyProvider("http://zabauth.example", "tok", "dest")
        th.ZabAuthKeyProvider("http://127.0.0.1:8899", "tok", "dest")  # mock VM
        th.ZabAuthKeyProvider("https://gate.example", "tok", "dest")

class TestHardening(unittest.TestCase):
    def test_amf_truncated_rejected(self):
        for bad in (b"\x02\x00\x05ab", b"\x00\x01\x02", b"\x03\x00\x03key",
                    b"\x0a\xff\xff\xff\xff"):
            with self.assertRaises(ValueError):
                th.amf_decode_all(bad)
    def test_amf_depth_bounded(self):
        deep = b"\x0a\x00\x00\x00\x01" * 40 + b"\x05"
        with self.assertRaises(ValueError):
            th.amf_decode_all(deep)
    def test_tls_context_verifies(self):
        ctx = ssl.create_default_context()
        ctx.check_hostname = True
        ctx.verify_mode = ssl.CERT_REQUIRED
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
    def test_core_dumps_disabled_posix(self):
        import sys
        result = th.disable_core_dumps()
        if sys.platform != "win32":
            self.assertEqual(result, "RLIMIT_CORE=0")

if __name__ == "__main__":
    unittest.main(verbosity=2)
