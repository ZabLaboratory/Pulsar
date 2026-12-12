"""Opt-in Windows hardware test. Only disposable local processes and loopback endpoints.

Run with a fresh directory, the packaged bin/64bit path, FFmpeg and websockets.
The test kills its primary renderer on purpose. Media stays in the work directory.
"""

import argparse
import asyncio
import importlib.util
import json
import os
from pathlib import Path
import secrets
import subprocess as sp
import sys
import websockets

repo = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "dual", repo / "scripts/probe-dual-lane.py"
)
dual = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = dual
spec.loader.exec_module(dual)


async def exercise(binary, out, encoder, rotations, hold):
    duration = 24 + 10 * rotations + hold
    out.mkdir(parents=True, exist_ok=False)
    exe = binary / "pulsar.exe"
    recv, ingress, egress = (dual.choose_port() for _ in range(3))
    token = secrets.token_hex(18)
    processes, engines, clients, files = [], [], [], []
    target = f"rtmp://127.0.0.1:{recv}/live"
    recording = out / "received.flv"
    source = out / "camera.ts"
    db = out / "camera.db"

    def launch(name, args, stdin=sp.DEVNULL):
        log = (out / (name + ".log")).open("wb")
        files.append(log)
        proc = sp.Popen(args, stdin=stdin, stdout=log, stderr=sp.STDOUT)
        processes.append(proc)
        return proc

    seen = 0

    async def expect(event):
        nonlocal seen
        for _ in range(200):
            lines = (out / "publisher.log").read_text().splitlines()
            for line in lines[seen:]:
                if not line.endswith("}"):
                    break
                seen += 1
                item = json.loads(line)
                if item["event"] == event:
                    print(event, flush=True)
                    return item
            if publisher.poll() is not None:
                break
            await asyncio.sleep(0.1)
        raise RuntimeError(f"No {event} from Theseus")

    async def call(i, request, data=None):
        ws, inbox = clients[i]
        result = await dual.request(
            inbox, ws, request, secrets.token_hex(8), data or {}
        )
        dual.assert_success(result, request)

    primary_killed = False
    try:
        # Fixed source color distinguishes genuine relay content from a black
        # bootstrap frame. A tone also exercises the AAC store and muxer.
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "color=red:s=640x360:r=30",
                "-f",
                "lavfi",
                "-i",
                "sine=frequency=660:sample_rate=48000",
                "-t",
                str(duration),
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-g",
                "30",
                "-bf",
                "0",
                "-c:a",
                "aac",
                "-ac",
                "2",
                "-f",
                "mpegts",
                source,
            ],
            check=True,
        )
        for i in range(2):
            os.environ.update(
                PULSAR_CONTINUUM_JOURNAL=str(out / f"engine{i}.journal"),
                PULSAR_RUNTIME_ROOT=str(out / f"runtime{i}"),
                PULSAR_DIRECTSHOW_LEGACY_ALIAS="0",
                PULSAR_LEGACY_ALIAS="disabled",
                PULSAR_FPS="30",
                PULSAR_RESOLUTION="640x360",
                PULSAR_NVENC_LOW_LATENCY="1",
            )
            os.environ.pop("PULSAR_CONTINUUM_SOCKET", None)
            engine = dual.PulsarProcess(
                exe, encoder, out, runtime_id=f"trinity-{secrets.token_hex(6)}"
            )
            engines.append(engine)
            engine.spawn()
            ready = engine.wait_for(dual.READY_RE, 45)
            engine.wait_for(dual.DUAL_READY_RE, 10)
            ws = await websockets.connect(
                ready.group(1), subprotocols=["obswebsocket.json"]
            )
            clients.append((ws, dual.Inbox()))
            await dual.identify(ws, engine.password)
            if not any(
                f"video encoder allocated: family={encoder} " in line
                for line in engine.lines
            ):
                raise RuntimeError("Encoder fallback")
            print("ready", i, flush=True)
        receiver = launch(
            "receiver",
            [
                "ffmpeg",
                "-v",
                "error",
                "-listen",
                "1",
                "-i",
                target + "/loopback-destination",
                "-map",
                "0",
                "-c",
                "copy",
                recording,
            ],
        )
        await asyncio.sleep(1)
        publisher = launch(
            "publisher",
            [
                binary / "pulsar-theseus.exe",
                "--target",
                target,
                "--listen",
                f"127.0.0.1:{ingress}",
                "--config-stdin",
                "--strict-contract",
            ],
            sp.PIPE,
        )
        with publisher.stdin:
            publisher.stdin.write(
                (
                    json.dumps(
                        dict(stream_key="loopback-destination", ingest_token=token)
                    )
                    + "\n"
                ).encode()
            )
        await expect("ingest_listening")
        relay = launch(
            "concordia",
            [
                binary / "pulsar-concordia.exe",
                "--db",
                db,
                "relay-ts",
                "--input",
                source,
                "--name",
                "camera",
                "--audio",
                "--egress-port",
                str(egress),
                "--wait-clients",
                "2",
                "--seconds",
                str(duration + 32),
            ],
        )
        await asyncio.sleep(1)
        for i in range(2):
            await call(i, "CreateScene", {"sceneName": "camera"})
            await call(
                i,
                "CreateInput",
                {
                    "sceneName": "camera",
                    "inputName": "relay",
                    "inputKind": "ffmpeg_source",
                    "sceneItemEnabled": True,
                    "inputSettings": {
                        "input": f"tcp://127.0.0.1:{egress}",
                        "is_local_file": False,
                        "restart_on_activate": False,
                        "close_when_inactive": False,
                        "buffering_mb": 1,
                        "reconnect_delay_sec": 1,
                    },
                },
            )
            await call(i, "SetCurrentProgramScene", {"sceneName": "camera"})
            await call(
                i,
                "SetStreamServiceSettings",
                {
                    "streamServiceType": "rtmp_custom",
                    "streamServiceSettings": {
                        "server": f"rtmp://127.0.0.1:{ingress}/ingest",
                        "key": token,
                    },
                },
            )
        await asyncio.sleep(4)
        await call(0, "StartStream")
        await expect("generation_committed")
        await call(1, "StartStream")
        await expect("standby_ready")
        # A rotation returns the original worker to Program, with the
        # other worker ready for the final deliberate process loss.
        for _ in range(rotations):
            for active in (0, 1):
                await asyncio.sleep(1)
                await call(active, "StopStream")
                await expect("failover")
                for _ in range(100):
                    ws, inbox = clients[active]
                    reply = await dual.request(
                        inbox, ws, "GetStreamStatus", secrets.token_hex(8), {}
                    )
                    dual.assert_success(reply, "GetStreamStatus")
                    if not reply["responseData"]["outputActive"]:
                        break
                    await asyncio.sleep(0.1)
                else:
                    raise RuntimeError("Stream did not stop")
                await call(active, "StartStream")
                await expect("standby_ready")
        await asyncio.sleep(2 + hold)
        engines[0].proc.kill()
        primary_killed = True
        await expect("failover")
        await asyncio.sleep(2)
        ws, inbox = clients[1]
        await dual.create_scene(inbox, ws, "backup", "green", dual.COLOR_GREEN_ABGR)
        await call(1, "SetCurrentProgramScene", {"sceneName": "backup"})
        await asyncio.sleep(3)
        if receiver.poll() is not None:
            raise RuntimeError("Receiver closed before end of test")
        await call(1, "StopStream")
        await asyncio.to_thread(engines[0].proc.wait, timeout=30)
        publisher.terminate()
        receiver.wait(timeout=15)
        if relay.wait(timeout=duration + 30) != 0:
            raise RuntimeError("Concordia failed")
    finally:
        from contextlib import ExitStack

        with ExitStack() as cleanup:
            for f in files:
                cleanup.callback(f.close)
            for proc in processes:
                if proc.poll() is None:
                    cleanup.callback(proc.wait, timeout=10)
                    cleanup.callback(proc.terminate)
            for i, engine in enumerate(engines):
                if i == 0 and primary_killed:
                    # Deliberate loss is a test stimulus, never a graceful exit.
                    if engine.shutdown_event_handle is not None:
                        cleanup.callback(
                            dual._windows_close_handle, engine.shutdown_event_handle
                        )
                else:
                    cleanup.callback(engine.shutdown)
            for ws, _ in clients:
                await ws.close()

    (worker_log,) = (out / "runtime1").rglob("pulsar.log")
    shutdown = worker_log.read_text(encoding="utf-8", errors="replace")
    if (
        "obs_frontend_remove_event_callback with no callbacks" in shutdown
        or "dropped=0" not in shutdown
    ):
        raise RuntimeError("Continuum did not detach and drain cleanly")
    media = sp.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-xerror",
            "-i",
            recording,
            "-map",
            "0:v",
            "-vf",
            "scale=1:1:flags=area",
            "-pix_fmt",
            "rgb24",
            "-fps_mode",
            "passthrough",
            "-enc_time_base",
            "1:1000",
            "-f",
            "rawvideo",
            "-",
            "-map",
            "0:a",
            "-f",
            "null",
            "-",
        ]
    )
    red = [
        r > 170 and g < 70 and b < 70
        for r, g, b in zip(media[::3], media[1::3], media[2::3])
    ]
    green = [
        g > 150 and r < 70 and b < 70
        for r, g, b in zip(media[::3], media[1::3], media[2::3])
    ]
    probe = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v:0",
                "-show_entries",
                "frame=pts",
                "-of",
                "json",
                recording,
            ]
        )
    )
    pts = [int(f["pts"]) for f in probe["frames"]]
    if len(pts) != len(red) or any(t >= u for t, u in zip(pts, pts[1:])):
        raise RuntimeError("Decoded presentation clock regressed")
    audio = json.loads(
        sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "a:0",
                "-show_entries",
                "packet=dts",
                "-of",
                "json",
                recording,
            ]
        )
    )
    dts = [int(p["dts"]) for p in audio["packets"]]
    if len(dts) < 2 or any(t >= u for t, u in zip(dts, dts[1:])):
        raise RuntimeError("Missing or regressing audio")
    report = json.loads((out / "concordia.log").read_text())
    events = [
        json.loads(line) for line in (out / "publisher.log").read_text().splitlines()
    ]
    switches = [ev for ev in events if ev["event"] == "failover"]
    if sum(ev["event"] == "egress_published" for ev in events) != 1:
        raise RuntimeError("Publication was not unique")
    if [(s["previous_epoch"], s["epoch"]) for s in switches] != [
        (n, n + 1) for n in range(1, 2 * rotations + 2)
    ]:
        raise RuntimeError("Missing or out-of-order failover")
    for i in range(2):
        status = sp.check_output(
            [binary / "continuum_tool.exe", "verify", out / f"engine{i}.journal"],
            text=True,
        )
        if "torn_tail=0" not in status or not int(status.split()[0].split("=")[1]):
            raise RuntimeError("Empty or torn worker journal")
        print(status.strip())
    if (
        report["egress"]["clients_peak"] != 2
        or report["audit"]["unexplained_holes"] != 0
    ):
        raise RuntimeError("Missing or incomplete source readers")
    gaps = [u - t for t, u in zip(pts, pts[1:])]
    print(
        json.dumps(
            {
                "video_interval_ms": [min(gaps), max(gaps)],
                "audio_packets": len(dts),
                "max_audio_interval_ms": max(u - t for t, u in zip(dts, dts[1:])),
                "decoded": len(red),
                "green": sum(green),
                "red": sum(red),
                "switches": switches,
                "relay": report,
            }
        )
    )
    if (
        len(red) < 120
        or sum(red[:60]) < 30
        or sum(green[-60:]) < 30
        or len(red) < hold * 28
        or max(gaps) > 150
        or max(u - t for t, u in zip(dts, dts[1:])) > 66
    ):
        raise RuntimeError("Missing video before or after failover")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("bin", type=Path)
    parser.add_argument("work", type=Path)
    parser.add_argument("--encoder", choices=("nvenc", "x264"), default="nvenc")
    parser.add_argument(
        "--rotations",
        type=int,
        default=0,
        help="Pairs of stop/restart handoffs before killing the primary",
    )
    parser.add_argument(
        "--hold",
        type=int,
        default=0,
        help="Additional seconds under load before process loss",
    )
    args = parser.parse_args()
    if not 0 <= args.rotations <= 20 or not 0 <= args.hold <= 600:
        parser.error("Use 0..20 rotations and 0..600 seconds of hold time")
    asyncio.run(
        exercise(
            args.bin.resolve(),
            args.work.resolve(),
            args.encoder,
            args.rotations,
            args.hold,
        )
    )
