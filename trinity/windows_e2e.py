"""Opt-in Windows hardware test. Only disposable local processes and loopback endpoints.

Run with a fresh directory, the packaged bin/64bit path, FFmpeg and websockets.
The test kills its primary renderer on purpose. Media stays in the work directory.
"""

import argparse
import asyncio
import importlib.util
import json
import os
import re
from pathlib import Path
import secrets
import signal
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


def internal_quiet_intervals(recording, video_span_ms):
    """Check both channels of this continuous-tone fixture after correcting PTS gaps."""
    analysis = sp.run(
        [
            "ffmpeg",
            "-v",
            "info",
            "-nostdin",
            "-xerror",
            "-i",
            recording,
            "-map",
            "0:a:0",
            "-af",
            "aresample=48000:async=1:min_hard_comp=0.010,"
            "silencedetect=n=-50dB:d=0.010:mono=1",
            "-f",
            "null",
            "-",
        ],
        stderr=sp.PIPE,
        text=True,
        errors="replace",
        check=True,
    )
    return [
        (int(channel), float(end), float(duration))
        for channel, end, duration in re.findall(
            r"channel: (\d+) \| silence_end: ([0-9.]+) \| silence_duration: ([0-9.]+)",
            analysis.stderr,
        )
        if float(end) - float(duration) <= video_span_ms / 1000 - 0.010
    ]


async def exercise(
    binary,
    out,
    encoder,
    rotations,
    hold,
    studio=False,
    mode=None,
    intra=False,
    preload=0,
    gateways=False,
    studio_dir=None,
    lead=0,
    restore=None,
    restore_inputs=None,
    retain=False,
    prime=8,
    drill=False,
    bands=1,
):
    if studio:
        mode = mode or "1080p60"
        if mode != "1080p60":
            raise ValueError("Studio qualification requires 1920x1080 at 60 fps")
    pipes = [secrets.token_hex(16) for _ in range(2)]
    clock_id = secrets.token_hex(8)
    width, height, fps = (1920, 1080, 60) if studio else (640, 360, 30)
    duration = 24 + 10 * rotations + hold
    out.mkdir(parents=True, exist_ok=False)
    exe = binary / "pulsar.exe"
    recv, ingress, egress = (dual.choose_port() for _ in range(3))
    alternate = None
    if drill:
        port = dual.choose_port()
        if port in (recv, ingress, egress):
            raise RuntimeError("Duplicate local ports")
        alternate = f"rtmp://127.0.0.1:{port}/live"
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
    studio_driver = None
    producer = None

    async def expect(event):
        nonlocal seen
        for _ in range(200):
            if producer is not None and producer.poll() not in (0, None):
                raise RuntimeError("Studio gateway failed during a handoff")
            if studio_driver is not None and studio_driver.poll() not in (0, None):
                raise RuntimeError("Studio terminated while waiting for a handoff")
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
        if studio:
            from cell.prove import fixture

            import frameproof

            show = fixture(out, width, height, 8, fps, duration * fps, True)
            frameproof.mark(out, show, gateways=gateways)
            if restore:
                del show["Cues"]
                (out / "show.json").write_text(json.dumps(show))
            if gateways and not restore_inputs:
                # The producer is a local test fixture, never part of the bundle.
                gateway_exe = out / "gateway-probe.exe"
                sp.run(
                    [
                        "go",
                        "build",
                        "-mod=readonly",
                        "-trimpath",
                        "-buildvcs=false",
                        "-o",
                        gateway_exe,
                        "./scanlines/testdata/gateways.go",
                    ],
                    cwd=repo / "trinity",
                    check=True,
                    timeout=90,
                )
        else:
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
            if studio:
                os.environ["PULSAR_STUDIO_PIPE"] = pipes[i]
                os.environ["PULSAR_STUDIO_PRIME_FRAMES"] = str(prime)
            else:
                os.environ.pop("PULSAR_STUDIO_PIPE", None)
            os.environ.update(
                PULSAR_CONTINUUM_JOURNAL=str(out / f"engine{i}.journal"),
                PULSAR_RUNTIME_ROOT=str(out / f"runtime{i}"),
                PULSAR_DIRECTSHOW_LEGACY_ALIAS="0",
                PULSAR_LEGACY_ALIAS="disabled",
                PULSAR_FPS=str(fps),
                PULSAR_RESOLUTION=f"{width}x{height}" if studio else "640x360",
                PULSAR_NVENC_LOW_LATENCY="1",
                PULSAR_STUDIO_INTRA="1" if intra else "0",
            )
            if intra:
                os.environ["PULSAR_STUDIO_CLOCK"] = clock_id
            if intra:
                os.environ["PULSAR_VIDEO_PRESET"] = (
                    "p1" if encoder == "nvenc" else "ultrafast"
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
            if studio and not any(
                f"video {width}x{height} @ {fps} fps" in line for line in engine.lines
            ):
                raise RuntimeError("Renderer boot format differs from the Studio show")
            print("ready", i, flush=True)
        if drill:
            # Sacrifice only this probe's private primary endpoint. Decode
            # the other endpoint across all three independent failures.
            first_sink = launch(
                "first-sink",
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
                    "-flush_packets",
                    "1",
                    out / "first.flv",
                ],
            )
        receiver = launch(
            "receiver",
            [
                "ffmpeg",
                "-v",
                "error",
                "-listen",
                "1",
                "-i",
                alternate + "/mirror-destination"
                if drill
                else target + "/loopback-destination",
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
                *(["--secondary-target", alternate] if drill else []),
                "--listen",
                f"127.0.0.1:{ingress}",
                "--config-stdin",
                "--strict-contract",
                "--preserve-cadence",
            ],
            sp.PIPE,
        )
        with publisher.stdin:
            publisher.stdin.write(
                (
                    json.dumps(
                        dict(
                            stream_key="loopback-destination",
                            ingest_token=token,
                            **(
                                {"secondary_stream_key": "mirror-destination"}
                                if drill
                                else {}
                            ),
                        )
                    )
                    + "\n"
                ).encode()
            )
        await expect("ingest_listening")
        if studio:
            studio_out = studio_dir or out / "show"
        else:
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
                    "inputKind": "pulsar_studio" if studio else "ffmpeg_source",
                    "sceneItemEnabled": True,
                    "inputSettings": {}
                    if studio
                    else {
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
        if studio:
            if gateways and not restore_inputs:
                producer = sp.Popen(
                    [gateway_exe, out, str(show["Frames"]), str(bands)],
                    creationflags=sp.ABOVE_NORMAL_PRIORITY_CLASS,
                    stdout=sp.PIPE,
                    stdin=sp.DEVNULL,
                )
                processes.append(producer)
                addresses = json.loads(
                    await asyncio.wait_for(
                        asyncio.to_thread(producer.stdout.readline), 10
                    )
                )
                if len(set(addresses)) != 8:
                    raise RuntimeError("Expected eight independent gateways")
                for src, addr in zip(show["Sources"], addresses, strict=True):
                    for key in ("Video", "Audio", "Loop"):
                        del src[key]
                    src.update(Live=addr, LiveRows=True)
                (out / "show.json").write_text(json.dumps(show))
            if restore_inputs:
                # The receiver must get all pictures from the recording.
                # No producer is started and no path points at a real clip.
                for src in show["Sources"]:
                    for key in ("Video", "Audio", "Loop"):
                        del src[key]
                    src.update(Live="127.0.0.1:1", LiveRows=True)
                (out / "show.json").write_text(json.dumps(show))
            relay = launch(
                "studio",
                [
                    binary / "pulsar-studio.exe",
                    "--show",
                    out / "show.json",
                    "--out",
                    studio_out,
                    "--twin",
                    *(["--hot-failover"] if drill else []),
                    *(["--restore", restore] if restore else ["--control"]),
                    *(["--restore-inputs", restore_inputs] if restore_inputs else []),
                    *(["--retain"] if retain else []),
                    "--strict-60",
                    "--buffer",
                    "0" if gateways or lead else "16",
                    "--commit-lead",
                    str(lead),
                    "--rows",
                    "--preload-mib",
                    str(preload),
                    "--discard",
                    "--pipes",
                    ",".join(pipes),
                ],
                sp.PIPE,
            )
            studio_driver = relay
        await asyncio.sleep(4)
        if relay.poll() is not None:
            raise RuntimeError("Source terminated before streaming")
        await call(0, "StartStream")
        await expect("generation_committed")
        await call(1, "StartStream")
        await expect("standby_ready")
        if drill:
            await asyncio.sleep(1)
            events = [
                json.loads(t)
                for t in (out / "publisher.log").read_text().splitlines()
                if t.endswith("}")
            ]
            if {
                e.get("destination") for e in events if e["event"] == "egress_published"
            } != {"primary", "secondary"}:
                raise RuntimeError("Expected two independent active publications")
            if (
                first_sink.poll() is not None
                or (out / "first.flv").stat().st_size < 4096
            ):
                raise RuntimeError("No media at the initial destination")
            first_sink.kill()
            first_sink.wait(timeout=5)
            await expect("egress_failed")
            await asyncio.sleep(1)
            workers = [
                json.loads(line)
                for line in (out / "studio.log").read_text().splitlines()
                if line.startswith("{") and line.endswith("}")
            ]
            (victim,) = [
                e
                for e in workers
                if e.get("event") == "worker_started"
                and e["slot"] == 0
                and e["generation"] == 1
            ]
            if relay.poll() is not None or any(
                e.get("event") == "worker_failed" for e in workers
            ):
                raise RuntimeError("Mixer loss preceded injection")
            # Like cell/prove.py, only the supervisor's private start
            # notification in a fresh directory can supply this PID.
            os.kill(victim["pid"], signal.SIGTERM)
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
        if studio and not restore:
            latest = json.loads(
                (studio_out / "frames.ndjson").read_text().splitlines()[-1]
            )["frame"]
            cue = show["Cues"][0]
            for step in range(1, 11):
                state = dict(cue, At=latest + 24 + step, Mix=100 * step)
                relay.stdin.write((json.dumps(state) + "\n").encode())
            relay.stdin.write(
                (
                    json.dumps(dict(cue, At=latest + 35, Program=1, Preview=0)) + "\n"
                ).encode()
            )
            relay.stdin.flush()
        elif not studio:
            ws, inbox = clients[1]
            await dual.create_scene(inbox, ws, "backup", "green", dual.COLOR_GREEN_ABGR)
            await call(1, "SetCurrentProgramScene", {"sceneName": "backup"})
        # A recorded cue may follow the two failure-injection waits.
        # Leave time for the archived dissolve to complete on replay.
        await asyncio.sleep(6 if restore else 3)
        if receiver.poll() is not None:
            raise RuntimeError("Receiver closed before end of test")
        await call(1, "StopStream")
        await asyncio.to_thread(engines[0].proc.wait, timeout=30)
        publisher.terminate()
        receiver.wait(timeout=15)
        driver_exit = relay.wait(timeout=duration + 30)
        if driver_exit and not studio:
            raise RuntimeError("Source process failed")
        if studio:
            if producer is not None and producer.wait(timeout=5) != 0:
                raise RuntimeError("Studio gateway failed")
            # A saturated input may still have the entire FIFO to drain.
            # Wait for the renderer's actual count, never infer it from EOF.
            await asyncio.to_thread(
                engines[1].wait_for,
                re.compile(rf"submitted={show['Frames']} underruns=\d+"),
                3,
            )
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

    if studio and encoder == "nvenc":
        for slot in (0, 1):
            (log,) = (out / f"runtime{slot}").rglob("pulsar.log")
            settings = log.read_text(encoding="utf-8", errors="replace")
            for name, value in (
                ("multipass", "disabled"),
                ("aq", "false"),
                ("preset", "p1"),
            ):
                matches = re.findall(rf"(?m)^\s*{name}:\s+(\S+)", settings)
                if not matches or any(m != value for m in matches):
                    raise RuntimeError(
                        f"Unexpected Studio NVENC {name} on renderer {slot}"
                    )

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
                "frame=pts,key_frame,pict_type,width,height",
                "-of",
                "json",
                recording,
            ]
        )
    )
    pts = [int(f["pts"]) for f in probe["frames"]]
    if studio and any(
        (f["width"], f["height"]) != (width, height) for f in probe["frames"]
    ):
        raise RuntimeError("Decoded Program dimensions changed")
    keyframes = sum(f["key_frame"] for f in probe["frames"])
    if intra and keyframes != len(pts):
        raise RuntimeError("Studio intra did not produce only random access frames")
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
    if studio:
        lines = [
            json.loads(t)
            for t in (out / "studio.log").read_text().splitlines()
            if t.startswith("{")
        ]
        if (
            not lines
            or not lines[-1].get("strict_60")
            or not lines[-1].get("rows")
            or lines[-1].get("commit_lead") != lead
            or lines[-1].get("restoring") != bool(restore)
            or lines[-1].get("recorded_inputs") != bool(restore_inputs)
        ):
            raise RuntimeError("Missing strict Studio summary")
        receipts = [
            json.loads(t)
            for t in (studio_out / "frames.ndjson").read_text().splitlines()
        ]
        if (
            [r["frame"] for r in receipts] != list(range(show["Frames"]))
            or not any(
                t.get("event") == "complete" and t["published"] == show["Frames"]
                for t in lines
            )
            or [t["slot"] for t in lines if t.get("event") == "engine_lost"] != [0]
        ):
            raise RuntimeError("Incomplete studio show or incorrect failed engine")
        for tick, record in enumerate(receipts):
            proof = record["receipt"]
            if f";missing={252 if not tick else 0};" not in proof:
                raise RuntimeError(f"Unexpected source gap at tick {tick}")
            for i, src in enumerate(show["Sources"]):
                index = tick - int(src["OffsetNS"] > 0)
                pts_ns = index * 1_000_000_000 // fps
                expect_cursor = (
                    "missing"
                    if index < 0
                    else f"1,{index},{pts_ns},{pts_ns + src['OffsetNS']},0,0"
                )
                if f";cam{i}={expect_cursor};" not in proof + ";":
                    raise RuntimeError(f"Incorrect source {i} at tick {tick}")
        journals = list((studio_out / "workers").glob("*.journal"))
        if len(journals) != 2:
            raise RuntimeError("Expected two complete studio journals")
        proofs = [r["receipt"] for r in receipts]
        if drill:
            lost = [e for e in lines if e.get("event") == "worker_failed"]
            if (
                len(lost) != 1
                or lost[0]["pid"] != victim["pid"]
                or lost[0]["slot"] != 0
            ):
                raise RuntimeError("Mixer loss did not match the injected process")
            if [
                (e["slot"], e["reason"]) for e in lines if e.get("event") == "switched"
            ] != [(1, "failure")]:
                raise RuntimeError("Verified standby did not take over")
            if [e["reason"] for e in lines if e.get("event") == "degraded"] != [
                "shared_memory"
            ]:
                raise RuntimeError("Missing explicit degraded state")
            # A deliberately killed worker may leave one torn final line.
            # Its complete records must agree with the surviving prefix.
            partial = studio_out / "workers" / "worker-0-1.journal"
            committed = partial.read_bytes().split(b"\n")[:-1]
            if (
                not committed
                or [row.split(b"\t")[8].decode() for row in committed]
                != proofs[: len(committed)]
            ):
                raise RuntimeError("Partial mixer journal differs from output")
            journals = [studio_out / "workers" / "worker-1-1.journal"]
        for path in [*journals, *([restore] if restore else [])]:
            if [
                event.split("\t")[8] for event in path.read_text().splitlines()
            ] != proofs:
                raise RuntimeError("Journal and Studio disagree on rendered content")
            facts = sp.check_output(
                [binary / "continuum_tool.exe", "verify", path], text=True
            )
            if (
                not facts.startswith(f"count={len(receipts)} ")
                or "torn_tail=0" not in facts
            ):
                raise RuntimeError("Invalid production journal")
        if (
            f"received={len(receipts)}" not in shutdown
            or f"submitted={len(receipts)} " not in shutdown
        ):
            raise RuntimeError("Surviving engine missed a frame")
        samples = sp.check_output(
            [
                "ffmpeg",
                "-v",
                "error",
                "-xerror",
                "-i",
                recording,
                "-vn",
                "-ac",
                "1",
                "-af",
                "pan=mono|c0=FL",
                "-f",
                "s16le",
                "-",
            ]
        )
        import array

        if max(array.array("h", samples), default=0) < 500:
            raise RuntimeError("No decoded program audio")
        sequence = frameproof.measure(recording, gateways=gateways)
        if sequence["frames"] != len(pts):
            raise RuntimeError("Incomplete frame identity readback")
        match = re.search(
            r"packed_prime=(\d+) selections=(\d+) queue_p95_ms=(\d+) queue_peak_us=(\d+)",
            shutdown,
        )
        if not match or int(match[1]) != prime or int(match[2]) != len(receipts):
            raise RuntimeError("Incomplete renderer queue measurement")
        report = {
            "renderer_queue": dict(
                prime=prime,
                samples=int(match[2]),
                p95_ms=int(match[3]),
                peak_us=int(match[4]),
            ),
            "drill": dict(mixer_lost_at=lost[0]["frame"], prefix=len(committed))
            if drill
            else None,
            "bands": bands,
            "gateways": 8 if gateways and not restore_inputs else 0,
            "retained_bytes": (studio_out / "inputs.pcf").stat().st_size
            if retain
            else 0,
            "internal_quiet": internal_quiet_intervals(recording, pts[-1] - pts[0])
            if drill
            else [],
            "studio": lines[-1],
            "engines": 2,
            "mode": mode,
            "identity": sequence,
        }
        for field in (
            "elapsed_ns",
            "input_ns",
            "cell_ns",
            "verify_ns",
            "emit_ns",
            "delivery_ns",
        ):
            values = sorted(r[field] for r in receipts)
            report[field] = [values[int(len(values) * q / 100)] for q in (50, 95, 99)]
    else:
        report = json.loads((out / "concordia.log").read_text())
    events = [
        json.loads(line) for line in (out / "publisher.log").read_text().splitlines()
    ]
    switches = [ev for ev in events if ev["event"] == "failover"]
    if drill:
        failures = [
            (e["destination"], e["egress_connections"])
            for e in events
            if e["event"] == "egress_failed"
        ]
        if failures != [("primary", 1)]:
            raise RuntimeError("Did not preserve exactly one healthy destination")
    if sum(ev["event"] == "egress_published" for ev in events) != 1 + int(drill):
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
    if not studio and (
        report["egress"]["clients_peak"] != 2
        or report["audit"]["unexplained_holes"] != 0
    ):
        raise RuntimeError("Missing or incomplete source readers")
    gaps = [u - t for t, u in zip(pts, pts[1:])]
    print(
        json.dumps(
            {
                "video_interval_ms": [min(gaps), max(gaps)],
                "video_span_ms": pts[-1] - pts[0],
                "decoded_dimensions": [
                    probe["frames"][0]["width"],
                    probe["frames"][0]["height"],
                ],
                "studio_discontinuity": any(
                    e["event"] == "studio_discontinuity" for e in events
                ),
                "audio_packets": len(dts),
                "min_audio_interval_ms": min(u - t for t, u in zip(dts, dts[1:])),
                "av_span_delta_ms": pts[-1] - pts[0] - (dts[-1] - dts[0]),
                "max_audio_interval_ms": max(u - t for t, u in zip(dts, dts[1:])),
                "decoded": len(red),
                "keyframes": keyframes,
                "b_frames": sum(f["pict_type"] == "B" for f in probe["frames"]),
                "green": sum(green),
                "red": sum(red),
                "switches": switches,
                "relay": report,
            }
        )
    )
    if studio:
        identity = report["identity"]
        if identity["invalid"] or identity["consecutive"] != len(pts) - 1:
            raise RuntimeError(
                "Studio receiver repeated, skipped or lost a picture marker"
            )
        if gateways and not (
            0 <= identity["first"][0] <= identity["last"][-1] < show["Frames"]
        ):
            raise RuntimeError("Gateway marker outside the show")
        if hold >= 51 and rotations >= 3 and pts[-1] - pts[0] < 60_000:
            raise RuntimeError("Less than a minute of received Program")
        if any(e["event"] == "studio_discontinuity" for e in events):
            raise RuntimeError("Theseus detected a Studio clock discontinuity")
        if abs(pts[-1] - pts[0] - (dts[-1] - dts[0])) > 66:
            raise RuntimeError("Audio and video spans differ by more than 66 ms")
        if abs((pts[-1] - pts[0]) * 60 - (len(pts) - 1) * 1000) >= 1000:
            raise RuntimeError("Studio video clock drifted by at least one frame")
        if any(s.get("alignment") != "studio-tick" for s in switches):
            raise RuntimeError("Studio handoff did not match the show clock")
        if report["studio"]["preparation_misses"]:
            raise RuntimeError("Late preparation in journal pipeline")
        if report["studio"]["over_budget"]:
            raise RuntimeError("Studio work exceeded the 1080p60 frame period")
        if (
            driver_exit
            or report["studio"]["missed_playout"]
            or report["studio"]["underruns"]
        ):
            raise RuntimeError("Studio missed a 1080p60 playout deadline")
        if f"submitted={len(receipts)} underruns=0" not in shutdown:
            raise RuntimeError("Surviving Studio input ran dry")
        # The Studio fixture uses AAC-LC with 1024 samples at 48 kHz.
        # A two-unit gap can be invisible in the aggregate A/V duration.
        if drill and any(not 20 <= u - t <= 23 for t, u in zip(dts, dts[1:])):
            raise RuntimeError("Studio cut lost or duplicated an AAC access unit")
        if drill and report["internal_quiet"]:
            raise RuntimeError("Internal silence in the continuous Studio test tone")
        if min(gaps) < 16 or max(gaps) > 17:
            raise RuntimeError("Studio receiver interval outside 16..17 ms")
    if (
        len(red) < 120
        or sum(red[:60]) < 30
        or sum(green[-60:]) < 30
        or len(red) < hold * (fps - 2)
        or min(gaps) < 1000 / fps - 2
        or max(gaps) > 1000 / fps + 2
        or max(u - t for t, u in zip(dts, dts[1:])) > 66
    ):
        raise RuntimeError(
            "Insufficient decoded media or receiver cadence outside limits"
        )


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
    parser.add_argument(
        "--studio",
        action="store_true",
        help="Drive both native engine inputs from the eight-source production pair",
    )
    parser.add_argument(
        "--mode",
        choices=("1080p60",),
        help="Studio always qualifies at 1920x1080, 60 Hz",
    )
    parser.add_argument(
        "--intra",
        action="store_true",
        default=None,
        help="Require a keyframe on every Studio frame",
    )
    parser.add_argument(
        "--preload-mib",
        type=int,
        help="Studio clip budget in MiB, default 192, zero for raw input",
    )
    parser.add_argument(
        "--gateways",
        action="store_true",
        help="Use eight independent lossless TCP test sources. Requires Go.",
    )
    parser.add_argument(
        "--studio-out",
        type=Path,
        help="Fresh Studio output directory on the production journal volume",
    )
    parser.add_argument("--commit-lead", type=int, default=0, choices=range(11))
    parser.add_argument(
        "--restore",
        type=Path,
        help="Replay a closed Studio journal with the same rotations and hold",
    )
    parser.add_argument(
        "--retain",
        action="store_true",
        help="Keep the eight gateway streams in inputs.pcf",
    )
    parser.add_argument(
        "--restore-inputs",
        type=Path,
        help="Use recorded gateway inputs without a live producer",
    )
    parser.add_argument("--prime-frames", type=int, default=8, choices=range(2, 9))
    parser.add_argument(
        "--failure-drill",
        action="store_true",
        help="Drop a destination, mixer and renderer on loopback",
    )
    parser.add_argument(
        "--bands",
        default=1,
        type=int,
        help="Number of distinct horizontal regions per gateway, up to 1080",
    )
    args = parser.parse_args()
    if args.failure_drill and (not args.studio or not args.commit_lead or args.restore):
        parser.error(
            "--failure-drill requires a new Studio show with positive commit lead"
        )
    if (
        not 1 <= args.bands <= 1080
        or args.bands > 1
        and (not args.gateways or args.restore)
    ):
        parser.error("--bands 2..1080 requires live gateways")
    if args.restore and (
        not args.studio
        or not args.commit_lead
        or not args.restore.is_file()
        or args.gateways != bool(args.restore_inputs)
    ):
        parser.error(
            "--restore requires a journal, --studio, positive --commit-lead and matching input mode"
        )
    if args.restore_inputs and (not args.restore or not args.restore_inputs.is_file()):
        parser.error("--restore-inputs requires a retained file and --restore")
    if args.retain and (not args.gateways or args.restore):
        parser.error("--retain requires live --gateways")
    if args.commit_lead and not args.studio:
        parser.error("--commit-lead requires --studio")
    if args.studio_out and (not args.studio or args.studio_out.exists()):
        parser.error("--studio-out requires --studio and an unused path")
    if args.gateways and (not args.studio or args.preload_mib is not None):
        parser.error("--gateways requires --studio and excludes file preloading")
    if args.intra and not args.studio:
        parser.error("--intra requires --studio")
    if not args.studio and (args.mode or args.preload_mib is not None):
        parser.error("--mode and --preload-mib require --studio")
    args.intra = args.studio
    if args.preload_mib is None:
        args.preload_mib = 192 if args.studio and not args.gateways else 0
    if not 0 <= args.preload_mib <= 256:
        parser.error("Use a clip budget of 0..256 MiB")
    if not 0 <= args.rotations <= 20 or not 0 <= args.hold <= 600:
        parser.error("Use 0..20 rotations and 0..600 seconds of hold time")
    asyncio.run(
        exercise(
            args.bin.resolve(),
            args.work.resolve(),
            args.encoder,
            args.rotations,
            args.hold,
            args.studio,
            args.mode,
            args.intra,
            args.preload_mib,
            args.gateways,
            args.studio_out.resolve() if args.studio_out else None,
            args.commit_lead,
            args.restore.resolve() if args.restore else None,
            args.restore_inputs.resolve() if args.restore_inputs else None,
            args.retain,
            args.prime_frames,
            args.failure_drill,
            args.bands,
        )
    )
