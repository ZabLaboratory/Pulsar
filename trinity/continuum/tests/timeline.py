"""Black-box checks for private input replay. No renderer or services required."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
import race
import lsml_track

TOOL = Path(sys.argv.pop(1)).resolve()
BASIS = hashlib.sha256(b"test-scene").hexdigest()
ROWS = '0\ta\t{"go":true}\n50\tb\t100%\n50\tc\tcafé\nend\t3\n'


class Timeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "source"
        self.plan = self.root / "plan"
        self.capture(self.path)

    def invoke(self, *args, data="", ok=True):
        result = subprocess.run([TOOL, *args], input=data, capture_output=True,
                                encoding="utf-8", timeout=10)
        self.assertEqual(result.returncode == 0, ok, (args, result.stderr, result.stdout[:150]))
        return result.stdout.splitlines()

    def capture(self, path, rows=ROWS, ok=True, profile="lsml-lsdp/1"):
        return self.invoke("inputs-v1", path, profile, BASIS, data=rows, ok=ok)

    def session(self, lines, *args, ok=True):
        return self.invoke("timeline-v1", self.path, *args, data=lines, ok=ok)[1:]

    def test_seek_edit_and_reload(self):
        original = self.path.read_bytes()
        reply = self.session(
            "seek\t50\nseek\t49\nfork\t1\noverride\t1\t1\tchanged\n"
            "inject\t2\t2\tfirst\nsave\t3\ncompare\t0\t3\n",
            "--save", self.plan)
        self.assertEqual(reply[:5], ["at\t2", "at\t0", "forked\t1\t1",
                                    "edited\t2\t1", "edited\t3\t2"])
        self.assertTrue(reply[5].startswith("saved\t3\t"))
        self.assertEqual(reply[7].split("\t")[1:8], ["1", "50", "b", "", "changed",
                                                        "100%", "override"])
        self.assertEqual(reply[8].split("\t")[4:8], ["first", "café", "café", "inject"])
        saved = self.plan.read_bytes()
        rows = self.session("compare\t0\t3\nmute\t0\t1\nreset\t1\t2\ncompare\t1\t2\n",
                            "--load", self.plan)
        self.assertEqual(reply[6:9], rows[:3])
        self.assertEqual(rows[6].split("\t")[4:8], ["", "", "100%", "mute"])
        self.assertEqual(rows[7].split("\t")[4:8], ["", "café", "café", "same"])
        self.assertEqual(self.plan.read_bytes(), saved)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertIn("torn_tail=0", self.invoke("verify", self.plan)[0])

    def test_refusals_do_not_advance(self):
        actual = self.session("mute\t0\t0\nfork\t3\nfork\t1\nfork\t2\nmute\t0\t1\n"
                              "mute\t1\t0\nreset\t1\t1\noverride\t1\t1\t\n"
                              "compare\t0\t513\nseek\t1x\nsave\t1\nmute\t1\t2\n")
        self.assertEqual(actual, ["error\tfork-required", "error\tout-of-range",
                                  "forked\t1\t1", "error\talready-forked",
                                  "error\tstale-revision", "error\tbefore-fork",
                                  "error\tno-edit", "error\tbad-payload", "error\tbad-window",
                                  "error\tbad-number", "error\tsave-unavailable", "edited\t2\t2"])

    def test_parent_binding_and_seals(self):
        self.session("fork\t0\nmute\t1\t0\nsave\t2\n", "--save", self.plan)
        other = self.root / "other"
        self.capture(other, ROWS.replace("café", "changed"))
        self.invoke("timeline-v1", other, "--load", self.plan, ok=False)
        self.invoke("timeline-v1", self.plan, ok=False)
        self.invoke("append-many", self.root / "facts", "12")
        self.invoke("timeline-v1", self.root / "facts", ok=False)
        for path in (self.path, self.plan):
            data = path.read_bytes()
            for bad in (data[:-1], data.rsplit(b"\n", 2)[0] + b"\n",
                        data.replace(b"intent", b"marker", 1)):
                path.write_bytes(bad)
                self.session("", "--load", self.plan, ok=False)
                self.assertEqual(path.read_bytes(), bad)
            path.write_bytes(data)
        for dest in (self.path, self.plan):
            pinned = dest.read_bytes()
            self.session("fork\t0\nsave\t1\n", "--save", dest, ok=False)
            self.assertEqual(dest.read_bytes(), pinned)
        self.assertEqual(self.session("compare\t0\t1\n", "--load", self.plan)[0].split("\t")[7], "mute")

    def test_bad_input_and_no_overwrite(self):
        for rows in ("end\t0\n", "0\ta\tx\n", ROWS[:-1], ROWS.replace("3\n", "4\n"),
                     ROWS.replace("50\tc", "49\tc"), ROWS.replace("50\tc", "50\tb"),
                     ROWS.replace("50\tc", "-1\tc"), ROWS.replace("café", "x"*8193),
                     ROWS.replace("café", "%"*8100), ROWS.replace("café", "x"*17000),
                     ROWS.replace("café", "x\x01"), ROWS.replace("café", "\t")):
            self.capture(self.plan, rows, ok=False)
            self.assertFalse(self.plan.exists())
        self.capture(self.plan, ok=False, profile="other")
        self.assertFalse(self.plan.exists())
        snapshot = self.path.read_bytes()
        self.capture(self.path, ok=False)
        self.assertEqual(self.path.read_bytes(), snapshot)

    def test_connector_is_explicit(self):
        no_render = f"need\tlsml-lsdp/1\t{BASIS}\trender"
        sim = "resimulate\t0\toriginal\t0\n"
        render = "render\t0\toriginal\t0\n"
        connect = f"connect\tlsml-lsdp/1\t{BASIS}\tresimulate\n"
        reply = self.session(render + connect.replace("lsml-lsdp", "generic") +
                             connect.replace(BASIS, "0"*64) + sim + connect + render +
                             sim + "decline\t1\tmissing-resource\n" + sim + "state\t2\t" + "1"*64 + "\n")
        self.assertEqual(reply[:6], [no_render, "error\tincompatible-connector",
                                     "error\tincompatible-connector",
                                     f"need\tlsml-lsdp/1\t{BASIS}\tresimulate",
                                     "connected\tresimulate", no_render])
        self.assertEqual(reply[7], "error\tconnector-declined")
        self.assertEqual(reply[8].split("\t")[3], BASIS)
        self.assertEqual(reply[9], "result\t0\toriginal\t0\t" + "1"*64 + "\t")
        for bad in ("", "state\t1\tx\n", "state\t2\t" + BASIS + "\n", "frame\t1\t" + BASIS + "\n"):
            self.session(connect + sim + bad, ok=False)

    def test_flat_lsml_import(self):
        scene = self.root / "scene.lsml"
        export = self.root / "orders.json"
        data = {"defaults": {"name": "A"}, "scene_version": "sha256:" + "0"*64}
        version = "sha256:" + hashlib.sha256(lsml_track.compact(data).encode()).hexdigest()
        data["scene_version"] = version
        scene.write_text(json.dumps(data))
        orders = [{"transactionId": f"{i:032x}", "id": i+1, "frame": i, "timeSec": i/60,
                   "lsdpSequence": i+2, "beforeHash": f"tree-sha256:{i:064x}",
                   "stateHash": f"tree-sha256:{i+1:064x}", "patch": {"name": str(i)}}
                  for i in range(2)]
        export.write_text(json.dumps({"scene": version, "orders": orders}))
        basis, head = lsml_track.import_track(TOOL, scene, export, self.plan, 60)
        rows = self.invoke("timeline-v1", self.plan, data="fork\t1\nrender\t1\tvariant\t1\n")
        self.assertEqual(rows[0].split("\t")[3], head)
        self.assertEqual(rows[-1], f"need\tlsml-lsdp/1\t{basis}\trender")
        orders[1]["beforeHash"] = orders[0]["beforeHash"]
        export.write_text(json.dumps({"scene": version, "orders": orders}))
        with self.assertRaisesRegex(ValueError, "discontinuous"):
            lsml_track.import_track(TOOL, scene, export, self.root / "bad", 60)
        data["defaults"]["name"] = "changed"
        scene.write_text(json.dumps(data))
        with self.assertRaisesRegex(ValueError, "identity"):
            lsml_track.import_track(TOOL, scene, export, self.root / "bad", 60)

    def test_frame_integrity(self):
        render = "render\t0\toriginal\t0\n"
        reply = self.session(f"connect\tlsml-lsdp/1\t{BASIS}\trender\n" + render +
                             f"state\t1\t{BASIS}\nframe\t2\t{BASIS}\n" + render +
                             "frame\t3\t" + "1"*64 + "\ncompare\t0\t1\n")
        self.assertEqual(reply[-3], "error\trender-diverged")
        self.assertEqual(reply[-2].split("\t")[9], BASIS)

    def test_resimulation_and_invalidation(self):
        source = self.root / "race"
        head = race.record(TOOL, source)
        c = race.Controller(TOOL, source, head, save=self.plan)
        self.addCleanup(c.close)
        original, pixels = c.show("original", 940)
        self.assertEqual(original[3], "SATO")
        self.assertEqual(c.steps, 941)
        c.fork()
        c.edit("override", race.BOOST, "coast")
        variant, other = c.show("variant", 940)
        self.assertEqual(variant[3], "VOSS")
        self.assertNotEqual(pixels, other)
        self.assertEqual(c.steps, 941 + 941 - race.BOOST)
        pin = c.call("saved", "save", c.revision)[2]
        before = c.steps
        c.edit("inject", 830, "boost")
        c.show("variant", 940)
        self.assertEqual(c.steps - before, 111)
        c.edit("reset", 830)
        c.edit("reset", race.BOOST)
        self.assertEqual(c.show("variant", 940), (original, pixels))
        self.assertEqual(c.show("original", 940), (original, pixels))
        loaded = race.Controller(TOOL, source, head, load=self.plan, plan_head=pin)
        self.addCleanup(loaded.close)
        self.assertEqual(loaded.show("variant", 940), (variant, other))


if __name__ == "__main__":
    unittest.main(verbosity=2)
