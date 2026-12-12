"""Run with python trinity/test_frameproof.py and FFmpeg with libx264 on PATH."""

from pathlib import Path
import subprocess as sp
import tempfile
import unittest

if __package__:
    from . import frameproof
    from .cell.prove import fixture
else:
    import frameproof
    from cell.prove import fixture


class FrameProofTest(unittest.TestCase):
    def test_bad_levels_and_complements(self):
        for cells in (
            [255, 0, 0, 0],
            [255, 0, 255, 255],
            [255, 0, 128, 255],
            [0, 255, 255, 0],
        ):
            self.assertIsNone(frameproof._decode(bytes(cells + [0, 255] * 3)))

    def test_gateway_high_bits(self):
        ticks = []
        for tick in (15, 16, 33, 32768, 65535):
            cells = bytearray([255, 0])
            for i in range(16):
                value = 255 * ((tick >> i) & 1)
                cells.extend([value, 255 - value])
            ticks.append(frameproof._decode(cells))
        self.assertEqual(ticks, [15, 16, 33, 32768, 65535])
        self.assertEqual(frameproof._summary(ticks, cycle=65536)["jumps"], 3)

    def test_cbr_sequence(self):
        with tempfile.TemporaryDirectory() as work:
            out = Path(work)
            show = fixture(out, 640, 360, 8, 60, 128, live=True)
            frameproof.mark(out, show)
            size = 640 * 360 * 4
            path = out / "c7"
            self.assertEqual(path.stat().st_size, 16 * size)
            original = bytes([10, 25, 30, 20]) * (640 * 360)
            recording = out / "probe.flv"
            with (
                path.open("rb") as source,
                sp.Popen(
                    [
                        "ffmpeg",
                        "-v",
                        "error",
                        "-f",
                        "rawvideo",
                        "-pixel_format",
                        "bgra",
                        "-video_size",
                        "640x360",
                        "-framerate",
                        "60",
                        "-i",
                        "-",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        "-b:v",
                        "800k",
                        "-minrate",
                        "800k",
                        "-maxrate",
                        "800k",
                        "-bufsize",
                        "800k",
                        "-x264-params",
                        "nal-hrd=cbr",
                        recording,
                    ],
                    stdin=sp.PIPE,
                ) as encoder,
            ):
                for i in range(128):
                    source.seek((i - (i == 64)) % 16 * size)
                    picture = source.read(size)
                    self.assertEqual(picture[: 64 * 640 * 4], original[: 64 * 640 * 4])
                    self.assertEqual(picture[96 * 640 * 4 :], original[96 * 640 * 4 :])
                    self.assertEqual(picture[(64 * 640 + 64) * 4 :][:4], b"\xff" * 4)
                    encoder.stdin.write(original if i == 67 else picture)
                encoder.stdin.close()
                self.assertEqual(encoder.wait(timeout=15), 0)
            report = frameproof.measure(recording)
            self.assertEqual(report["frames"], 128)
            self.assertEqual(report["valid"], 127)
            self.assertEqual(report["first"], list(range(16)))
            self.assertEqual(report["last"], list(range(16)))
            self.assertEqual(report["before"]["longest"], 60)
            self.assertEqual(report["after"]["longest"], 60)
            self.assertEqual(report["longest"], 64)
            self.assertEqual(report["consecutive"], 123)
            self.assertEqual(report["repeats"], 1)
            self.assertEqual(report["jumps"], 1)
            self.assertEqual(report["invalid"], 1)
            self.assertEqual(
                report["anomalies"],
                [
                    dict(index=64, previous=15, current=15),
                    dict(index=65, previous=15, current=1),
                    dict(index=67, previous=2, current=None),
                ],
            )


if __name__ == "__main__":
    unittest.main()
