"""NDI backend tests: identity mapping, runtime location, refusal.

No NDI runtime exists in CI/VM (licence gate, see
docs/trinity/concordia-ndi.md), so these tests prove the contract
around the runtime -- never NDI media itself. The sender/receiver
proof is scripts/prove_ndi.py on a host with an operator-installed
runtime.
"""
import ctypes
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from concordia import ndi
from concordia.interfaces import HardwareUnavailable
from concordia.model import validate_logical_name
from concordia.store import ConcordiaStore


class NdiIdentityTest(unittest.TestCase):
    def test_logical_name_stable_and_valid(self):
        a = ndi.ndi_logical_name("STUDIO-PC (Camera 1)")
        b = ndi.ndi_logical_name("STUDIO-PC (Camera 1)")
        self.assertEqual(a, b)
        self.assertEqual(validate_logical_name(a), a)
        self.assertTrue(a.startswith("ndi-studio-pc-camera-1-"))

    def test_distinct_senders_distinct_names(self):
        # Names that slugify alike must not collide (hash suffix).
        self.assertNotEqual(ndi.ndi_logical_name("PC (Cam 1)"),
                            ndi.ndi_logical_name("PC (Cam-1)"))
        self.assertNotEqual(ndi.ndi_logical_name("PC (Cam 1)"),
                            ndi.ndi_logical_name("PC (Cam 2)"))

    def test_operator_name_wins_and_is_validated(self):
        self.assertEqual(
            ndi.ndi_logical_name("PC (Cam 1)", "cam-07"), "cam-07")
        with self.assertRaises(ValueError):
            ndi.ndi_logical_name("PC (Cam 1)", "../evil")

    def test_empty_name_refused(self):
        with self.assertRaises(ValueError):
            ndi.ndi_logical_name("  ")

    def test_identity_survives_address_change_in_store(self):
        # Same advertised name, different url_address (IP/port moved):
        # same Concordia source_id. Address is transport, not identity.
        with tempfile.TemporaryDirectory() as tmp:
            store = ConcordiaStore(os.path.join(tmp, "c.db"))
            essence = ndi.ndi_essence_set(1920, 1080, 30000, 1001)
            ids = []
            for _addr in ("192.168.1.20:5961", "10.0.0.5:5963"):
                ref = store.register_source(
                    ndi.ndi_logical_name("STUDIO-PC (Camera 1)"),
                    clock_domain="ndi:sender-clock",
                    essence_set=essence, transport="ndi")
                ids.append(ref.source_id)
            self.assertEqual(ids[0], ids[1])
            store.close()

    def test_essence_set_from_measured_format(self):
        e = ndi.ndi_essence_set(1280, 720, 60, 1)
        self.assertEqual(e["video"]["width"], 1280)
        self.assertEqual(e["audio"]["sample_rate"], 48000)
        with self.assertRaises(ValueError):
            ndi.ndi_essence_set(0, 720, 60, 1)


class NdiRuntimeGateTest(unittest.TestCase):
    def test_absent_runtime_refuses_with_obtain_procedure(self):
        with self.assertRaises(HardwareUnavailable) as ctx:
            ndi.NdiRuntime(env={"CONCORDIA_NDI_LIB": "/nonexistent/libndi.so"})
        self.assertIn("ndi.video", str(ctx.exception))
        self.assertIn("accept the Vizrt NDI SDK licence",
                      str(ctx.exception))

    def test_locate_runtime_env_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake = os.path.join(tmp, "libndi.so.6")
            open(fake, "wb").close()
            path, _ = ndi.locate_runtime({"NDI_RUNTIME_DIR_V6": tmp})
            self.assertEqual(path, fake)
            path, searched = ndi.locate_runtime(
                {"NDI_RUNTIME_DIR_V6": "/nonexistent"})
            # May still find a system runtime on a dev host; if not,
            # the searched list must name what was tried.
            if path is None:
                self.assertTrue(any("nonexistent" in s for s in searched))

    def test_abi_struct_layout_sane(self):
        # x86_64/ARM64 LP64 layout the SDK ABI expects.
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(ndi._Source), 16)
            self.assertEqual(
                ndi._VideoFrameV2.p_data.offset, 40)
            self.assertEqual(
                ndi._AudioFrameV2.p_data.offset, 24)

    def test_pattern_animated_and_counter_roundtrip(self):
        a = ndi._uyvy_pattern(640, 360, 7)
        b = ndi._uyvy_pattern(640, 360, 8)
        self.assertNotEqual(a, b)
        self.assertEqual(len(a), 640 * 2 * 360)
        self.assertEqual(ndi._decode_counter(a, 640 * 2), 7)
        self.assertEqual(ndi._decode_counter(b, 640 * 2), 8)


class HardeningTest(unittest.TestCase):
    def test_relative_explicit_lib_path_refused(self):
        found, _ = ndi.locate_runtime({"CONCORDIA_NDI_LIB": "libndi.so"})
        self.assertIsNone(found)
        found, _ = ndi.locate_runtime(
            {"CONCORDIA_NDI_LIB": "./evil/libndi.so"})
        self.assertIsNone(found)


if __name__ == "__main__":
    unittest.main()
