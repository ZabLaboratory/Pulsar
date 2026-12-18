# Pulsar 5.0.1 status

**Windows x64 · 13 December 2026** · [Signed tag](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.1) · [Source](https://github.com/ZabLaboratory/Pulsar/commit/516855ab58858eeba6f0c673ca6e65c336a6c4f2) · [Download verification](DISTRIBUTION.md)

## Next patch under qualification

Source version 5.0.2 adds the [host-owned animation layer](contracts/animation-layer.md)
to the client package. Hosts may prewarm one silent browser input, route that
same input to existing scenes and park it with disabled references between cues.
The host retains animation timing and scene-switch admission. This SDK change
does not change native composition or authorize a Take.

The published archive inventory below remains 5.0.1 until the 5.0.2 tag workflow
produces and verifies its Windows archives and matching host tarballs.

## Deployment decision

| Environment | Current scope | Before use |
| --- | --- | --- |
| Supervised Windows workstation | Suitable for a rehearsed local profile with an operator and a fallback. | Run the [preflight](OPERATIONS.md#before-the-show) on the installed build. Keep the previous runtime usable. |
| Professional event | Full-event endurance and venue delivery remain open. | Use the actual cameras, graphics, audio interfaces and ingest. Verify both ends continuously for the expected show duration. |
| High availability | Local component handoffs exercised. Independent host loss and network partition remain open. | Validate independent power and network paths, single-publisher authority, takeover and recovery on separate machines. |
| Linux | Source build available. Qualification deferred. | See [developer notes](linux-port/INSTALL.md). GitHub ships no Linux 5.0.1 binary. |
| macOS | No supported build or release. | Use the Windows distribution. |

## What ships

Both Windows editions include the headless engine, the local WebSocket interface, dual-lane scene control, recording, replay and the [Trinity tools](trinity/README.md). Full adds the browser runtime. Device access, drivers and optional SDKs determine which features a particular installation can use.

The [5.0.1 workflow](https://github.com/ZabLaboratory/Pulsar/actions/runs/49112469305) attaches six files on GitHub. Both Windows editions support [interactive Continuum replay](trinity/continuum-replay.md). Each extracted `continuum_tool.exe` passed all eight timeline tests, including rejection of invalid input and replay after editing a branch. Both `pulsar.exe` binaries reported `5.0.1`. The three host packages use the same release version. npm registry publication requires a separate manual action.

After download, the two ZIPs and three host tarballs matched the artifacts built by the tag workflow. The release manifest matched the Full ZIP. An isolated Node host started each edition with its matching launcher, authenticated over loopback, read the version and capabilities and shut down the process. These checks cover installation and interactive replay. They do not measure broadcast performance.

For a connected LSML scene, [Vector Cup in Orion](https://github.com/ZabLaboratory/Orion/tree/main/cmd/vector-cup)
is a separate integration example. It exercises edits during playback,
alternative winners, save and import, and repeatable composite digests
after a seek. The 60 Hz simulation uses its own clock. Output cadence
and on-air delivery have their own qualification.

## Previous release

The [5.0.0 release](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.0) is still available for rollback. Its [workflow](https://github.com/ZabLaboratory/Pulsar/actions/runs/49011637472) attached all six files to GitHub before registry publication failed. Its Continuum tool predates interactive input replay.

## Checks on the installation instructions

The [5.0.0 Windows verification record](../evidence/local-20261212-pulsar-handbook/jarvis/20261212T193200Z-qualification.json) covers the six published files, a standalone Node host using the GitHub tarballs, real browser capture, media transitions and the Studio reconstruction example. The Studio example is a functional check at 640 × 360 and 30 fps. Its first frame missed the deadline. Use the separate timing results below when sizing a show.

## What was measured

The measurements below apply to 5.0.0 and its rehearsals. The 5.0.1 replay checks do not establish end-to-end video timing.

| Test boundary | Observation | Limit |
| --- | --- | --- |
| Released ZIPs | Both start and report 5.0.0. Light returned an operational scene switch over authenticated loopback. Full committed three switches and recorded 337 frames at 1920 × 1080, 60/1. | The 5.617-second Full recording contained 105 red frames, an eight-frame fade, 111 green frames, another eight-frame fade and 105 red frames. This checks scene content over a short interval. |
| Native CI | [Main](https://github.com/ZabLaboratory/Pulsar/actions/runs/49010282157) and tag each ran 39 passing tests. Two GPU cases were skipped in CI and passed on the local Windows setup. | Hardware availability differs across machines. |
| Clocked Studio rehearsal | Two pre-release runs on a Ryzen 7 3800X and RTX 3070 scheduled 6,300 of 6,300 frames each in 105 seconds. Eight synthetic inputs, stereo 48 kHz, NVENC, six frames of lead and four frames of priming. | The heavier measured delivery offset peaked at 16.453 ms against a 16.667 ms budget. A denser eight-source workload exceeded budget. The released ZIP needs its own endurance run. |
| Receiver and local recovery | The two decoded samples contained 4,125 and 4,168 consecutive frames. Seven encoder handoffs per run and local component loss were exercised. | Each receiver sample spans only part of its run. A separate switching stress test exceeded packet latency and memory targets. Physical display timing remains unmeasured. |

The supported target is **1080p60**. A file header, average fps or zero process exit alone cannot demonstrate that every frame arrived on time. Follow [the measurement procedure](QUALIFICATION.md) before extending this decision to another workload.
