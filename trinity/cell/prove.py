"""Black-box checks for released executables. No application code is imported."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import struct
import subprocess as sp
import tempfile


def fixture(work, width, height, count, fps, frames, live=False):
    sources = []
    for i in range(count):
        color = bytes([20 + i, 20 + i, 210, 255])
        if i == 1:
            color = bytes([20, 210, 20, 255])
        if i >= 6:
            color = bytes([10, 25, 30, 20 if live else 128])
        (work / f"c{i}").write_bytes(color * (width * height))
        samples = [
            (i + 1) * (1 if t % 80 < 40 else -1) * 1000 for t in range(48000 // fps)
        ]
        (work / f"a{i}").write_bytes(
            b"".join(struct.pack("<hh", t, -t) for t in samples)
        )
        sources.append(
            dict(
                Name=f"cam{i}",
                Video=f"c{i}",
                Audio=f"a{i}",
                Epoch=1,
                OffsetNS=0 if i < 2 else i * 1000000,
                Loop=True,
            )
        )
    keys = [6, 7] if count == 8 else [-1, -1]
    cues = [dict(At=0, Program=0, Preview=1, Mix=0, Keys=keys, Gains=[100] * count)]
    if not live:
        cues = [
            dict(
                cues[0],
                At=i,
                Mix=500 if i % 2 else 0,
                Program=i % (count - 2),
                Preview=(i + 1) % (count - 2),
            )
            for i in range(0, frames, 3)
        ]
    data = dict(
        Width=width,
        Height=height,
        FPS=fps,
        Frames=frames,
        Ring=3,
        AgeMS=90,
        Multiview=True,
        Sources=sources,
        Cues=cues,
    )
    (work / "show.json").write_text(json.dumps(data))
    return data


def check_cell(binary, work):
    # Four moving sources. The fourth runs 20 ms ahead of the common clock.
    # Hold the first camera briefly, then let its previous sample expire.
    def packet(t, restore=False):
        bus = 0 if t < 5 else t % 4
        cue = "-" if restore else f"{t} {bus} 1 0 -1 -1 1000 0 0 0 0 0 0 0"
        p = bytearray(f"PCF5 {t} 32 16 25 4 4 65 1\n{cue}\n".encode())
        for j in range(4):
            if j == 0 and t in (2, 3):
                p += b"-\n"
                continue
            p += f"c{j} 1 {t} {t * 40000000} 0 {20000000 if j == 3 else 0} 1 1\n".encode()
            p += bytes((t % 256, j, 128, 255)) * 512
            p += struct.pack("<hh", t + 1, -t - 1) * 1920
        return struct.pack("<I", len(p)) + p

    exe = binary / "pulsar-cell"
    journal = work / "live.journal"
    primary = [exe, "--journal", journal]
    frames = 273
    args = [
        binary / "pulsar-twin",
        "--worker",
        exe,
        "--work-dir",
        work / "pair",
        "--switch-at",
        "180",
        "--checkpoint-window",
        "5",
        "--replay-mib",
        "2",
    ]
    if os.name == "nt":
        args[2] = exe.with_suffix(".exe")
    combined = bytearray()
    with sp.Popen(args, stdin=sp.PIPE, stdout=sp.PIPE, stderr=sp.PIPE) as pair:
        try:
            events = [json.loads(pair.stderr.readline()) for _ in range(2)]
            first = events[0]
            assert first["event"] == "worker_started" and first["slot"] == 0
            for t in range(frames):
                if t == 110:
                    # PID is from the supervisor's private start notification.
                    os.kill(first["pid"], signal.SIGTERM)
                pair.stdin.write(packet(t))
                pair.stdin.flush()
                prefix = pair.stdout.read(4)
                (size,) = struct.unpack("<I", prefix)
                assert 0 < size < 32768
                b = pair.stdout.read(size)
                combined.extend(prefix + b)
                h, receipt, raw = b.split(b"\n", 2)
                assert h == f"PGM5 {t} 32 16 25 4 4 65 1".encode()
                bus = 0 if t < 5 else t % 4
                pick = 1 if t == 2 else t - (bus == 3)
                color = (
                    bytes((0, 0, 0, 255))
                    if t == 3
                    else bytes((pick % 256, bus, 128, 255))
                )
                assert raw[:2048] == color * 512, t
                level = 0 if t in (2, 3) else t + 1
                assert raw[2048:-2048] == struct.pack("<hh", level, -level) * 1920
                assert f";tally={1 << bus},2;".encode() in receipt
                assert hashlib.sha256(raw).hexdigest().encode() in receipt
            pair.stdin.close()
            assert pair.wait(10) == 0
            events += [json.loads(line) for line in pair.stderr]
        finally:
            if pair.poll() is None:
                pair.kill()
    assert [e["frame"] for e in events if e["event"] == "switched"] == [110, 180], (
        events
    )
    assert any(e["event"] == "restored" and e["mode"] == "checkpoint" for e in events)
    stream = b"".join(packet(i) for i in range(frames))
    assert sp.check_output(primary, input=stream) == combined
    saved = journal.read_bytes()
    assert sp.run(primary, input=stream, capture_output=True).returncode
    assert saved == journal.read_bytes()
    tool = binary / "continuum_tool"
    status = sp.check_output([tool, "verify", journal])
    assert status.startswith(b"count=273 ") and b"torn_tail=0" in status
    stripped = b"".join(packet(i, True) for i in range(frames))
    restore = [exe, "--journal", work / "recreated", "--restore", journal]
    assert sp.check_output(restore, input=stripped) == combined
    bad = bytearray(stripped)
    bad[175] ^= 1
    for i, data in enumerate(
        [bad, stripped[:-1], stripped[:3], b"\xff" * 4, packet(0) + packet(0)]
    ):
        restore[2] = work / f"bad{i}"
        failed = sp.run(restore, input=data, capture_output=True)
        assert failed.returncode and (i != 0 or not failed.stdout)
    print(
        json.dumps(
            dict(
                program=frames,
                replay=frames,
                switches=[110, 180],
                faults=5,
                sha256=hashlib.sha256(combined).hexdigest(),
            )
        )
    )


def compare_rows(binary, work):
    """Compare every output byte, including dense rows and unaligned bitmaps."""
    import random

    rng = random.Random(801)
    width, height, count = 80, 44, 37
    data = fixture(work, width, height, 8, 60, count)
    for slot in range(8):
        with (work / f"c{slot}").open("wb") as stream:
            for t in range(7):
                row = b""
                for y in range(height):
                    if y == 0 or t == 0 or rng.randrange(5) == 0:
                        row = rng.randbytes(width * 4)
                    stream.write(row)
    for i, cue in enumerate(data["Cues"]):
        cue["Mix"] = (0, 1000, 1, 999, 333, 500)[i % 6]
        cue["Keys"] = ([-1, -1], [6, -1], [-1, 7], [6, 7])[i % 4]
    # At tick ten byte 69 is a space, but the first token is a source.
    data["Sources"][0]["Name"] = "clip." + "x" * 43
    data["Cues"][1]["Gains"] = [0] * 8
    manifest = work / "show.json"
    manifest.write_text(json.dumps(data))
    modes = [
        ("raw", []),
        ("rows", ["--rows", "--twin", "--switch-at", "0", "--retain"]),
        ("packed", ["--rows", "--portable", "--preload-mib", "1"]),
    ]
    if os.name == "nt":
        for lead in (1, 10):
            modes.append(
                (
                    f"pipelined{lead}",
                    [
                        "--pace",
                        "--rows",
                        "--twin",
                        "--commit-lead",
                        str(lead),
                        "--switch-at",
                        "12",
                    ],
                )
            )
    for label, flags in modes:
        dest = work / label
        result = sp.run(
            [binary / "pulsar-studio", "--show", manifest, "--out", dest, *flags],
            capture_output=True,
            check=True,
            timeout=30,
        )
        if label.startswith("pipelined"):
            assert json.loads(result.stdout)["commit_lead"] == int(label[9:])
            receipts = [
                json.loads(line)["receipt"]
                for line in (dest / "frames.ndjson").read_text().splitlines()
            ]
            assert len(receipts) == count
            for slot in (0, 1):
                events = (
                    (dest / "workers" / f"worker-{slot}-1.journal")
                    .read_text()
                    .splitlines()
                )
                assert [line.split("\t")[8] for line in events] == receipts
        if label == "rows":
            events = [json.loads(line) for line in result.stderr.splitlines()]
            assert [e["frame"] for e in events if e["event"] == "switched"] == [0]
        if label != "raw":
            for name in ("program.bgra", "multiview.bgra", "audio.s16le"):
                assert (dest / name).read_bytes() == (work / "raw" / name).read_bytes()
    source = (work / "rows" / "inputs.pcf").read_bytes()
    journal = work / "rows" / "workers" / "worker-1-1.journal"
    if os.name == "nt":
        check_paced_restore(binary, work, data, journal)
    replay = sp.run(
        [binary / "pulsar-cell", "--journal", work / "replay", "--restore", journal],
        input=source,
        capture_output=True,
        check=True,
        timeout=30,
    )
    assert replay.stdout.count(b"PGR5 ") == count
    start = source.index(b"\n", source.index(b"\n", source.index(b"\n", 4) + 1) + 1) + 1
    assert source[start + 4] & 1
    for index, (at, mask) in enumerate([(start, 1), (start + 4, 1), (start + 9, 128)]):
        invalid = bytearray(source)
        invalid[at] ^= mask
        bad = sp.run(
            [binary / "pulsar-cell", "--journal", work / f"bad{index}"],
            input=invalid,
            capture_output=True,
            timeout=15,
        )
        assert bad.returncode != 0 and not bad.stdout and b"scanline" in bad.stderr
    print(
        json.dumps(dict(scanline_frames=count, invalid_planes=3, raw_equivalent=True))
    )


def check_paced_restore(binary, work, data, journal):
    """Recover a changing scene from a closed journal without replaying cues."""
    manifest = work / "without-cues.json"
    backup = journal.read_bytes()
    plain = {k: v for k, v in data.items() if k != "Cues"}

    def rebuild(label, *, source=journal, show=plain, extra=()):
        manifest.write_text(json.dumps(show))
        target = work / label
        result = sp.run(
            [
                binary / "pulsar-studio", "--show", manifest, "--out", target,
                "--twin", "--rows", "--pace", "--commit-lead", "10",
                "--switch-at", "12", "--restore", source, *extra,
            ],
            input=b"", capture_output=True, timeout=15,
        )
        if label in ("restored", "retained"):
            assert result.returncode == 0, result.stderr
            assert json.loads(result.stdout)["restoring"]
            assert json.loads(result.stdout)["recorded_inputs"] == (label == "retained")
            events = [json.loads(line) for line in result.stderr.splitlines()]
            assert [e["frame"] for e in events if e["event"] == "switched"] == [12]
            proofs = [line.split("\t")[8] for line in backup.decode().splitlines()]
            assert len(proofs) == data["Frames"]
            for slot in (0, 1):
                dest = target / "workers" / f"worker-{slot}-1.journal"
                assert [line.split("\t")[8] for line in dest.read_text().splitlines()] == proofs
            for name in ("program.bgra", "multiview.bgra", "audio.s16le"):
                assert (target / name).read_bytes() == (work / "raw" / name).read_bytes()
        else:
            assert result.returncode and not result.stdout
            for name in ("program.bgra", "multiview.bgra", "audio.s16le", "frames.ndjson"):
                output = target / name
                assert not output.exists() or not output.stat().st_size
            if label in ("too-short", "too-long", "damaged"):
                assert not list((target / "workers").glob("*.journal"))

    rebuild("restored")
    inputs = work / "rows" / "inputs.pcf"
    disconnected = dict(plain, Sources=[
        {**{k: v for k, v in src.items() if k not in ("Video", "Audio", "Loop")},
         "Live": "127.0.0.1:1", "LiveRows": True}
        for src in data["Sources"]
    ])
    rebuild("retained", show=disconnected, extra=("--restore-inputs", inputs))
    corrupted = work / "altered.pcf"
    damaged_packet = bytearray(inputs.read_bytes())
    # Corrupt the first packet's PCM while preserving its header and length.
    damaged_packet[3 + struct.unpack_from("<I", damaged_packet)[0]] ^= 1
    corrupted.write_bytes(damaged_packet)
    rebuild("wrong-packet", show=disconnected, extra=("--restore-inputs", corrupted))
    rebuild("too-short", show=dict(plain, Frames=data["Frames"] - 1))
    rebuild("too-long", show=dict(plain, Frames=data["Frames"] + 1))
    rebuild("with-cues", show=data)
    rebuild("with-control", extra=("--control",))
    damaged = work / "broken.journal"
    damaged.write_bytes(backup[:-16])
    rebuild("damaged", source=damaged)
    media = work / "c0"
    original = media.read_bytes()
    try:
        media.write_bytes(bytes([original[0] ^ 1]) + original[1:])
        rebuild("wrong-media")
    finally:
        media.write_bytes(original)
    assert journal.read_bytes() == backup
    print(json.dumps(dict(paced_reconstruction=data["Frames"], retained_replay=data["Frames"], rejected_restores=7)))


def pipeline_bounds(binary, work):
    import mmap
    import secrets

    # Cross the former 243-slot limit, then wrap every pointer table.
    for ring in (231, 232, 240):
        count = ring + 13
        data = fixture(work, 80, 44, 4, 120, count)
        data["Ring"] = ring
        manifest = work / "show.json"
        manifest.write_text(json.dumps(data))
        dest = work / str(ring)
        sp.run(
            [binary / "pulsar-studio", "--show", manifest, "--out", dest,
             "--twin", "--pace", "--rows", "--commit-lead", "10", "--discard"],
            check=True,
            capture_output=True,
            timeout=30,
        )
        lines = (dest / "frames.ndjson").read_text().splitlines()
        assert len(lines) == count and json.loads(lines[-1])["frame"] == count - 1
    name = secrets.token_hex(16)
    env = dict(os.environ, PULSAR_STUDIO_IO=f"{name} 64 15 64 10 30")
    with mmap.mmap(-1, 64 * 17, tagname="Local\\Pulsar5-" + name):
        for start in (20, 21, 29):
            journal = work / f"tail{start}"
            result = sp.run(
                [binary / "pulsar-cell", "--journal", journal, "--resume-at", str(start)],
                input=b"", env=env, capture_output=True, timeout=10,
            )
            reason = b"incomplete pipelined show" if start == 20 else b"invalid pipelined restore"
            assert result.returncode and not result.stdout and reason in result.stderr
            assert journal.exists() == (start == 20)
    print(json.dumps(dict(rings=[231, 232, 240], rejected_late_resumes=2)))


def studio(binary, work, width, height, fps, frames, discard=False, preload=0):
    data = fixture(work, width, height, 8, fps, frames)
    if not discard:
        # Frame 6 repeats the buses, keys and clip IDs from frame 0.
        # A cached picture must still reflect the new audio gains.
        data["Cues"][2]["Gains"] = [0] * 8
        (work / "show.json").write_text(json.dumps(data))
    out = work / "out"
    command = [binary / "pulsar-studio", "--show", work / "show.json", "--out", out]
    if preload:
        command[1:1] = ["--preload-mib", str(preload), "--reuse-mib", "256"]
    run = sp.check_output(
        command
        + ["--twin", "--switch-at", str(frames // 2)]
        + (["--discard"] if discard else [])
    )
    timings = [json.loads(x) for x in (out / "frames.ndjson").read_text().splitlines()]
    assert len(timings) == frames
    assert all(f";frame={i};" in x["receipt"] for i, x in enumerate(timings))
    times = sorted(x["elapsed_ns"] / 1e6 for x in timings[min(5, frames // 2) :])
    print(
        json.dumps(
            dict(
                json.loads(run),
                preload_mib=preload,
                size=[width, height],
                fps=fps,
                stage_p50_ms={
                    key: sorted(row[key] for row in timings[5:])[len(timings[5:]) // 2]
                    / 1e6
                    for key in ("input_ns", "cell_ns", "verify_ns", "emit_ns")
                    if len(timings) > 5 and key in timings[0]
                },
                p50=times[len(times) // 2],
                p95=times[int(len(times) * 0.95)],
                p99=times[int(len(times) * 0.99)],
            )
        )
    )
    if discard:
        return
    assert (out / "audio.s16le").read_bytes()[0:4] == struct.pack("<hh", 300, -300)

    # Independently evaluate a known opaque bus and two half-alpha layers.
    def over(src, dst):
        return (src * 128 + dst * 127 + 127) // 255

    assert (out / "program.bgra").read_bytes()[width * height * 4 * 2] == over(
        10, over(10, 20)
    )
    assert ";tally=193,2;" in timings[2]["receipt"]
    # Both independent workers must resolve the same immutable video IDs.
    # PCM and routing continue to change. Rebuild without the source paths.
    cached = work / "cached"
    sp.check_output(
        [
            *command[:-1],
            cached,
            "--preload-mib",
            "1",
            "--reuse-mib",
            "1",
            "--retain",
            "--twin",
            "--switch-at",
            "25",
            "--pace",
            "--buffer",
            "4",
        ]
    )
    for name in ("program.bgra", "multiview.bgra", "audio.s16le"):
        assert (out / name).read_bytes() == (cached / name).read_bytes()
    block = 4 * (48000 // fps)
    pcm = (cached / "audio.s16le").read_bytes()
    assert any(pcm[5 * block : 6 * block]) and not any(pcm[6 * block : 9 * block])
    portable = work / "portable"
    sp.check_output(
        [
            *command[:-1],
            portable,
            "--portable",
            "--preload-mib",
            "1",
            "--reuse-mib",
            "1",
        ]
    )
    for name in ("program.bgra", "multiview.bgra", "audio.s16le"):
        assert (portable / name).read_bytes() == (out / name).read_bytes()
    catalog = cached / "clips.bgra"
    env = dict(os.environ, PULSAR_STUDIO_CLIPS=str(catalog))
    inputs = (cached / "inputs.pcf").read_bytes()
    replay_cmd = [
        binary / "pulsar-cell",
        "--restore",
        cached / "workers" / "worker-1-1.journal",
    ]

    def rebuild(name):
        return sp.run(
            [replay_cmd[0], "--journal", work / name, *replay_cmd[1:]],
            input=inputs,
            capture_output=True,
            env=env,
            timeout=15,
        )

    restored = rebuild("clip-replay")
    assert restored.returncode == 0, restored.stderr
    result = restored.stdout
    for i in range(frames):
        (n,) = struct.unpack_from("<I", result)
        _, _, pixels = result[4 : n + 4].split(b"\n", 2)
        assert pixels == b"".join(
            (out / name).read_bytes()[i * step : (i + 1) * step]
            for name, step in (
                ("program.bgra", width * height * 4),
                ("audio.s16le", 192000 // fps),
                ("multiview.bgra", width * height * 4),
            )
        )
        result = result[n + 4 :]
    assert not result
    broken = bytearray(catalog.read_bytes())
    broken[0] ^= 1
    catalog.write_bytes(broken)
    assert rebuild("bad-clip").returncode != 0
    print(json.dumps(dict(preload_replay=frames, modified_catalog_rejected=True)))
    del data["Cues"]
    (work / "show.json").write_text(json.dumps(data))
    command[-1] = work / "rebuilt"
    sp.check_output(command + ["--restore", out / "workers" / "worker-1-1.journal"])
    for name in ("program.bgra", "multiview.bgra", "audio.s16le"):
        assert (out / name).read_bytes() == (work / "rebuilt" / name).read_bytes()


def gateways(binary, work):
    """Eight independent loopback senders, one source hole, one cell loss."""
    import socket
    import threading
    import time
    from contextlib import ExitStack

    total = 48
    width, height = 64, 32

    def send(listener, j):
        # Break input zero during a partial sample. The replacement repeats
        # tick eight with deliberately different pixels and resumes at twelve.
        # Neither the partial frame nor stale data may reach Program or replay.
        sessions = (range(9), [8, *range(12, total)]) if j == 0 else (range(total),)
        for connection, ticks in enumerate(sessions):
            with listener.accept()[0] as c:
                for t in ticks:
                    value = 250 if connection and t == 8 else t
                    c.sendall(
                        struct.pack("<Q", t)
                        + bytes([value, j, 180, 255]) * (width * height)
                        + struct.pack("<hh", 100 * j, -100 * j) * 1920
                    )
                if not connection and j == 0:
                    c.sendall(struct.pack("<Q", 9) + b"truncated")

    with ExitStack() as stack:
        sources = []
        threads = []
        for j in range(8):
            listener = stack.enter_context(socket.socket())
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            listener.settimeout(8)
            sources.append(
                dict(
                    Name=f"input{j}",
                    Epoch=7,
                    Live="127.0.0.1:" + str(listener.getsockname()[1]),
                )
            )
            thread = threading.Thread(target=send, args=(listener, j), daemon=True)
            thread.start()
            threads.append(thread)
        path = work / "gateways.json"
        path.write_text(
            json.dumps(
                dict(
                    Width=width,
                    Height=height,
                    FPS=25,
                    Frames=total,
                    Ring=3,
                    AgeMS=60,
                    Multiview=True,
                    Sources=sources,
                    Cues=[
                        dict(At=0, Program=0, Preview=1, Keys=[-1, -1], Gains=[100] * 8)
                    ],
                )
            )
        )
        out = work / "network"
        args = [
            binary / "pulsar-studio",
            "--show",
            path,
            "--out",
            out,
            "--pace",
            "--twin",
            "--retain",
            "--switch-at",
            "37",
        ]
        with sp.Popen(args, stdout=sp.PIPE, stderr=sp.PIPE) as studio:
            try:
                first = json.loads(studio.stderr.readline())
                assert first["event"] == "worker_started" and first["slot"] == 0
                deadline = time.monotonic() + 8
                while (out / "frames.ndjson").read_bytes().count(b"\n") < 18:
                    if studio.poll() is not None or time.monotonic() > deadline:
                        raise AssertionError("show stalled")
                    time.sleep(0.005)
                os.kill(first["pid"], signal.SIGTERM)
                output, logs = studio.communicate(timeout=10)
                assert studio.returncode == 0, logs
            finally:
                if studio.poll() is None:
                    studio.kill()
        for thread in threads:
            thread.join(3)
            assert not thread.is_alive()
        events = [json.loads(line) for line in logs.splitlines()]
        assert any(
            t["event"] == "restored" and t["mode"] == "checkpoint" for t in events
        ), events
        assert [t["reason"] for t in events if t["event"] == "switched"] == [
            "failure",
            "planned",
        ]
        receipts = [
            json.loads(x)["receipt"]
            for x in (out / "frames.ndjson").read_text().splitlines()
        ]
        assert len(receipts) == total
        raw = (out / "program.bgra").read_bytes()
        for t, receipt in enumerate(receipts):
            gap = 9 <= t < 12
            assert f";missing={int(gap)};" in receipt, (t, receipt)
            pixel = bytes([0, 0, 0, 255]) if gap else bytes([t, 0, 180, 255])
            assert raw[t * 8192 : (t + 1) * 8192] == pixel * 2048
        with (out / "inputs.pcf").open("rb") as f:
            replay = sp.check_output(
                [
                    binary / "pulsar-cell",
                    "--journal",
                    work / "network-replay",
                    "--restore",
                    out / "workers" / "worker-1-1.journal",
                ],
                stdin=f,
            )
        for t in range(total):
            (size,) = struct.unpack_from("<I", replay)
            _, proof, media = replay[4 : size + 4].split(b"\n", 2)
            assert (
                proof.decode() == receipts[t]
                and media[:8192] == raw[t * 8192 : (t + 1) * 8192]
            )
            replay = replay[size + 4 :]
        assert not replay
        print(
            json.dumps(
                dict(
                    gateways=8,
                    reconnects=1,
                    missing=3,
                    recovered=total,
                    metrics=json.loads(output),
                )
            )
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("bin", type=Path)
    cli.add_argument(
        "--bench", nargs=4, type=int, metavar=("WIDTH", "HEIGHT", "RATE", "COUNT")
    )
    cli.add_argument("--preload-mib", type=int, default=0)
    args = cli.parse_args()
    if not __debug__:
        raise RuntimeError("run without -O")
    with tempfile.TemporaryDirectory() as d:
        path = Path(d)
        if args.bench:
            studio(args.bin.resolve(), path, *args.bench, True, args.preload_mib)
        else:
            check_cell(args.bin.resolve(), path)
            (path / "rowcheck").mkdir()
            compare_rows(args.bin.resolve(), path / "rowcheck")
            if os.name == "nt":
                (path / "bounds").mkdir()
                pipeline_bounds(args.bin.resolve(), path / "bounds")
            gateways(args.bin.resolve(), path)
            studio(args.bin.resolve(), path, 64, 32, 30, 72)
