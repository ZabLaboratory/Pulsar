"""Measurement script for the packaged native Studio on private loopback.

Pass the extracted bin/64bit directory and an unused working directory.
Exit 1 signals a missed deadline, incorrect selection or a source gap.
Each sender changes the same pixels on every tick. Use --wire-rows to
transmit only literal rows. Increase --bands to vary vertical density. The default sends all 8,294,400 BGRA bytes. No render cache is used.
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
from pathlib import Path
import socket
import struct
import subprocess as sp


def feed(listener, slot, count, wire_rows, bands):
    bgra = bytes([20 + slot, 30, 180, 90 if slot >= 6 else 255])
    mask = bytearray(135)
    rows = bytearray()
    for y in range(1080):
        band = y * bands // 1080
        if wire_rows and y > 1 and band == (y - 1) * bands // 1080:
            continue
        mask[y // 8] |= 1 << (y % 8)
        rows += (bgra[:1] + bytes([30 + band % 40]) + bgra[2:]) * 1920
    packet = bytearray(8)
    if wire_rows:
        packet += struct.pack("<I", 4 + len(mask) + len(rows)) + mask
    first = len(packet)
    packet += rows
    packet += struct.pack("<hh", slot * 100, -slot * 100) * 800
    with listener.accept()[0] as link:
        link.settimeout(8)
        for tick in range(count):
            struct.pack_into("<Q", packet, 0, tick)
            for x in range(16):
                packet[first + 4 * x] = (tick * 17 + x + slot) % 256
            link.sendall(packet)


def run(binary, root, n, count, wire_rows, lead=0, bands=1):
    root.mkdir(parents=True, exist_ok=False)
    sources, jobs, cues = [], [], []
    with ExitStack() as stack, ThreadPoolExecutor(n) as pool:
        for i in range(n):
            sock = stack.enter_context(socket.socket())
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            sock.settimeout(10)
            jobs.append(pool.submit(feed, sock, i, count, wire_rows, bands))
            sources.append(
                dict(
                    Name=f"input{i}",
                    Epoch=1,
                    LiveRows=wire_rows,
                    Live=f"127.0.0.1:{sock.getsockname()[1]}",
                )
            )
        for t in range(0, count, 10):
            a = (t // 10) % min(n, 6)
            cues.append(
                dict(
                    At=t,
                    Program=a,
                    Preview=(a + 1) % min(n, 6),
                    Mix=500 if t % 20 else 0,
                    Keys=[6, 7] if n == 8 else [-1, -1],
                    Gains=[100] * n,
                )
            )
        path = root / "show.json"
        path.write_text(
            json.dumps(
                dict(
                    Width=1920,
                    Height=1080,
                    FPS=60,
                    Frames=count,
                    Ring=3,
                    AgeMS=90,
                    Multiview=True,
                    Sources=sources,
                    Cues=cues,
                )
            ),
            encoding="utf-8",
        )
        proc = sp.run(
            [
                binary / "pulsar-studio.exe",
                "--show",
                path,
                "--out",
                root / "show",
                "--strict-60",
                "--rows",
                "--commit-lead",
                str(lead),
                "--twin",
                "--switch-at",
                "60",
                "--discard",
            ],
            stdout=sp.PIPE,
            timeout=30 + count / 30,
        )
        failures = 0
        for job in jobs:
            try:
                job.result()
            except OSError:
                failures += 1
    result = json.loads(proc.stdout)
    result["sender_failures"] = failures
    rows = [
        json.loads(line)
        for line in (root / "show" / "frames.ndjson").read_text().splitlines()
    ]
    if [r["frame"] for r in rows] != list(range(count)):
        raise ValueError("Incomplete receipt sequence")
    lost = sum(";missing=0;" not in row["receipt"] for row in rows)
    incorrect = sum(
        f";input{i}=1,{t}," not in row["receipt"]
        for t, row in enumerate(rows)
        for i in range(n)
    )
    timings = {
        k: round(sorted(row[k + "_ns"] for row in rows)[count // 2] / 1e6, 4)
        for k in ("elapsed", "cell", "input", "verify")
    }
    result.update(
        sources=n,
        bands=bands,
        wire_rows=wire_rows,
        dimensions=[1920, 1080],
        fps=60,
        frames_with_gaps=lost,
        incorrect_cursors=incorrect,
        p50_ms=timings,
        unique_media=len(
            {r["receipt"].split(";output=")[1].split(";")[0] for r in rows}
        ),
    )
    passed = not (
        proc.returncode
        or failures
        or lost
        or incorrect
        or result["missed_playout"]
        or result["over_budget"]
        or result["underruns"]
    )
    print(json.dumps(dict(result, passed=passed)))
    return int(not passed)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("bin", type=Path)
    cli.add_argument("work", type=Path)
    cli.add_argument("--sources", type=int, choices=(4, 8), default=8)
    cli.add_argument("--frames", type=int, default=120)
    cli.add_argument("--wire-rows", action="store_true")
    cli.add_argument("--commit-lead", type=int, default=0, choices=range(11))
    cli.add_argument("--bands", type=int, default=1)
    args = cli.parse_args()
    if not 1 <= args.bands <= 1080:
        cli.error("Use 1..1080 bands")
    if not 61 <= args.frames <= 3600:
        cli.error("Use 61..3600 frames")
    raise SystemExit(
        run(
            args.bin.resolve(),
            args.work.resolve(),
            args.sources,
            args.frames,
            args.wire_rows,
            args.commit_lead,
            args.bands,
        )
    )
