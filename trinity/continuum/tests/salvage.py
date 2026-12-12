"""Crash boundaries for Studio PCF5R retention. Run in an isolated directory."""
import hashlib
from pathlib import Path
import struct
import subprocess
import sys
import tempfile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fixture(frame, previous, large=False):
    width, height = (1024, 256) if large else (8, 4)
    fmt = f"{width} {height} 60 1 2 50 0"
    route = "0 0 0 0 -1 -1 1000 0 0 0 0 0 0 0"
    ns = frame * 10**9 // 60
    bitmap = b"\xff" * 32 if large else b"\x01"
    pixels = bytes(width * 4 * (height if large else 1))
    plane = struct.pack("<I", 4 + len(bitmap) + len(pixels)) + bitmap + pixels
    samples = f"cam 1 {frame} {ns} 0 0 1 1\n".encode() + plane + bytes(3200)
    body = f"PCF5R {frame} {fmt}\n{route}\n".encode() + samples
    packet = struct.pack("<I", len(body)) + body
    n = len(samples)
    digest = sha(samples) if n < 1 << 20 else sha("".join(
        sha(samples[i*n//4:(i+1)*n//4]) for i in range(4)).encode())
    payload = (f"{route};format={fmt};frame={frame};rows=1;tally=1,1;missing=0;"
               f"input={digest};output={'a'*64};cursors;cam=1,{frame},{ns},{ns},0,0")
    fields = [str(frame), str(ns), str(ns), "marker" if frame else "take", "0", "PGM", "cam", payload]
    head = sha(("continuum-v2" + "".join(f"|{len(x)}:{x}" for x in [previous]+fields)).encode())
    return packet, ("\t".join(["v2", *fields, previous, head]) + "\n").encode(), head


def test(root, tool, cell=None):
    inputs, journal = root / "in.pcf", root / "cell.journal"
    p, a, head = fixture(0, "0"*64)
    q, b, _ = fixture(1, head)

    def run(name, media, log, expected=None, *options):
        inputs.write_bytes(media)
        journal.write_bytes(log)
        dest = root / name
        proc = subprocess.run([tool, "salvage", inputs, journal, dest, *options],
                              capture_output=True, text=True, timeout=15)
        assert inputs.read_bytes() == media and journal.read_bytes() == log
        if expected is None:
            assert proc.returncode == 1 and not dest.exists(), proc
            return
        assert proc.returncode == 0, proc
        assert proc.stdout.strip() == expected + " on_air=unknown", proc
        assert media.startswith((dest / "inputs.pcf").read_bytes())
        assert log.startswith((dest / "worker.journal").read_bytes())
        verify = subprocess.check_output([tool, "verify", dest / "worker.journal"], text=True)
        assert "torn_tail=0" in verify
        return dest

    one = "frames=1 input_frames=1 journal_frames=1 input_torn_bytes="
    out = run("tail", p+q[:29], a+b[:23], one+"29 journal_torn_bytes=23")
    assert (out / "inputs.pcf").read_bytes() == p and (out / "worker.journal").read_bytes() == a
    assert subprocess.run([tool, "salvage", inputs, journal, out], capture_output=True).returncode == 1
    assert (out / "inputs.pcf").read_bytes() == p and (out / "worker.journal").read_bytes() == a
    run("prefix", p+q[:2], a, one+"2 journal_torn_bytes=0")
    run("ahead", p+q, a, "frames=1 input_frames=2 journal_frames=1 input_torn_bytes=0 journal_torn_bytes=0")
    run("behind", p, a+b, "frames=1 input_frames=1 journal_frames=2 input_torn_bytes=0 journal_torn_bytes=0")
    out = run("cap", p+q, a+b, "frames=1 input_frames=2 journal_frames=2 input_torn_bytes=0 journal_torn_bytes=0",
              "--frames", "1")
    assert (out / "inputs.pcf").read_bytes() == p and (out / "worker.journal").read_bytes() == a
    run("empty", p[:12], a)
    run("hash", p+q[:-1]+b"x", a+b, None, "--frames", "1")
    run("chain", p, a+b.replace(b"cam", b"cat"))
    _, broken, _ = fixture(1, "0"*64)
    run("link", p+q, a+broken)
    run("order", p+p, a+b)
    run("length", p+b"\xff"*4, a)
    run("zero", p+b"\x00"*4, a)
    run("plane", p+q.replace(struct.pack("<IB", 37, 1), struct.pack("<IB", 37, 3)), a)
    run("version", p.replace(b"PCF5R", b"PCF5 "), a)
    run("line", p, a+b"x"*16385)
    run("badcap", p, a, None, "--frames", "-1")
    big, event, _ = fixture(0, "0"*64, True)
    run("large", big, event, one+"0 journal_torn_bytes=0")
    run("format", big, a)

    if cell:
        # Kill only our child after its first synchronous response, while
        # the second request is incomplete and stdin is still open.
        crashed = root / "crashed.journal"
        with subprocess.Popen([cell, "--journal", crashed], stdin=subprocess.PIPE,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                proc.stdin.write(p + q[:24])
                proc.stdin.flush()
                prefix = proc.stdout.read(4)
                size, = struct.unpack("<I", prefix)
                reply = prefix + proc.stdout.read(size)
                assert len(reply) == size+4 and proc.poll() is None
            finally:
                proc.kill()
                proc.wait(timeout=5)
        saved = run("interrupted", p+q[:24], crashed.read_bytes(), one+"24 journal_torn_bytes=0")
        restored = subprocess.check_output([cell, "--journal", root / "restored.journal",
                                            "--restore", saved / "worker.journal"],
                                           input=(saved / "inputs.pcf").read_bytes())
        assert restored == reply

        for index, packet in enumerate((p+q, big)):
            original = root / f"source{index}.journal"
            media = subprocess.check_output([cell, "--journal", original], input=packet)
            entries = original.read_bytes()
            count = 2 - index
            dest = run(f"live{index}", packet+p[:8], entries+b"v2",
                       f"frames={count} input_frames={count} journal_frames={count} input_torn_bytes=8 journal_torn_bytes=2")
            rebuilt = subprocess.check_output([cell, "--journal", root / f"new{index}.journal",
                                               "--restore", dest / "worker.journal"],
                                              input=(dest / "inputs.pcf").read_bytes())
            assert rebuilt == media


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        test(Path(tmp), *sys.argv[1:])
