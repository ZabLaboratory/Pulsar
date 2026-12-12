# Changelog

All notable changes to Pulsar are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [5.0.0] - 2026-12-12

- Add Studio, dual production cells, eight clocked inputs, two key layers,
  Program audio, multiview and tally. Studio is opt-in on Windows.
- Integrate Concordia frame selection and Continuum journals, including
  offline recovery of verified input and receipt prefixes.
- Add Theseus dual publication, clock-aligned handoffs and recovery of
  retained AAC units. External identity providers remain optional.
- Ship the 5.0.0 TypeScript client and matching Windows bundle launchers.
  The scene-switch v1 wire contract remains in place.
- See [qualification, migration and rollback](docs/releases/5.0.0.md)
  for the tested profiles, known limits and operational checks.

## [3.0.3] - 2026-12-10

- Present GPU-ready Vision textures on Program output (#307).
- Update production dependencies (#308).
- Report the compiled release version with `pulsar.exe --version` before initializing the media runtime.

## [3.0.0] - 2026-09-07

Pulsar 3.0.0 delivers the dual-lane Preview/Program production core, isolated concurrent runtimes, correlated production telemetry, and measured Windows readback improvements. The release includes the TypeScript client and both Windows x64 bundles.

### Scope and comparison baseline

- Previous release: [v2.0.0b](https://github.com/ZabLaboratory/Pulsar/releases/tag/v2.0.0b), commit `514f504db0521035973f576d3ab03788b1b3bf52`.
- Product source reviewed through `3ba9ab8d21eed9f29009fcb6b7b9674643402236` (PR #288); 70 reachable commits since that baseline, including merged branch history.
- Source diff before this release's version/changelog metadata: 268 files changed, 68,231 insertions and 1,115 deletions. These totals include tests, documentation and evidence; they are not a measure of product-code growth.
- [Full release comparison](https://github.com/ZabLaboratory/Pulsar/compare/v2.0.0b...v3.0.0).
- The dual-lane ADR and approved Amendment 1 are closed through #255. Optional extensions retain their documented limitations.

### Added

- **Hot A/B production lanes:** independent physical lanes remain alive while their On-Air and Preview roles alternate. Stable Program and Preview views keep downstream outputs attached throughout a Cut.
- **Frame-boundary atomic Cut:** preparation, admission, commit and abort behavior is exposed through `pulsar.scene-switch.v1`, with command/intent identities, revisions, ordering, stale rejection and idempotent retries.
- **Dual-lane scene-switch runtime:** Preview changes are isolated from Program; preparation freezes the admitted state, and the old On-Air lane becomes editable only after the committed exchange.
- **Fade and Stinger transitions:** dual-lane transition execution and corresponding validation are included. Enable `PULSAR_DUAL_LANE_TRANSITIONS=1` to opt in; the default remains Cut.
- **Runtime isolation:** every Node-spawned process receives a validated `runtimeInstanceId`, private `runtimeDir`, instance lock and dedicated configuration/log/recording namespace. Automatic free-port selection avoids inheriting one shared WebSocket port.
- **Namespaced DirectShow returns:** per-instance queue identities and explicit legacy-alias lease behavior support concurrent runtimes. Legacy aliases remain single-owner resources.
- **Correlated latency instrumentation:** raw Program, DirectShow return, encode requests/completion, output enqueue/interleaver/callback, RTMP receipt and decoded-frame observations have separate boundaries and identities.
- **Configurable telemetry signals:** bounded encoder-stage observations and selector-controlled callbacks allow observation cost to be controlled separately from production optimizations.
- **D3D11 return transport:** an explicitly selected transport, capability reporting, shared-texture path, consumer liveness and CPU fallback diagnostics. Its presence is not a universal performance guarantee.
- **Structured TypeScript diagnostics:** typed transport/runtime errors, canonical action outcomes and optional `onPrismLog` events cover client operations and spawned-runtime lifecycle failures while retaining legacy response fields.
- **Native validation tools:** GPU pending-packet scheduling/failure probes, return-queue concurrency checks, content-timestamp tests and a native RTMP decoder provide reproducible evidence at actual packet/frame boundaries.
- **Operator UX specification and harness:** Preview/On-Air and T-bar interaction, keyboard and accessibility scenarios are documented and exercised in a mock/headless consumer harness. This does not ship a production T-bar UI.

### Changed

- Preserve stable active `video_t` bindings and hot producer activation across lane exchanges, including equal-view swaps.
- Keep Program audio on a common stable route across Cuts. Preview mutation does not switch Program audio implicitly.
- Move DirectShow consumer-lease polling off the per-frame publication path.
- Elide unnecessary Preview/Program return copies when no consumer is active; use bulk copies for tightly packed NV12 planes.
- Pipeline Preview and Program return publication and expose the associated stage costs.
- Reduce selected GPU encoder startup/output waiting and safely lower the existing NVENC ultra-low-latency output delay without reducing codec quality settings.
- **Promote current-frame CPU readback on qualified hardware:** automatic activation is limited to Windows, NV12, 1920x1080, 60/1 fps, CPU encoding and a physical graphics adapter. Other configurations retain the historical path.
- Align current-frame readback presentation timestamps with the audio timeline, keeping content time distinct from encoded/media time.
- Add a guarded Windows incremental-build path covering the frontend API, D3D11 and required native components; allow an explicit upstream build directory and preserve full-build CEF capability.
- Publish `@clodocapeo/pulsar-client`, `@clodocapeo/pulsar-bundle` and `@clodocapeo/pulsar-bundle-full` at 3.0.0, with matching bundle/client dependencies. Internal validation workspaces resolve the same client/runtime generation.

### Fixed

- Reject ambiguous DirectShow queue namespaces instead of attaching to an unintended runtime.
- Resolve libobs data/plugins from the executable location when a process runs from its private working directory.
- Harden shared return queues: validate mappings before atomic reads, retain read-only consumer access, accept committed mapped views and keep NV12 setup/bootstrap live.
- Address CPU mapping and consumer-lease collisions, D3D11 producer/consumer liveness, stale registrations and session cleanup.
- Move consumer registration to producer-owned communication and use a producer-authoritative read-only ABI with authenticated private-helper returns.
- Make pipeline telemetry counters atomic and ensure selectors actually control callback registration.
- Retain valid equal-clock DirectShow stage observations rather than treating finite-resolution zero durations as absent data.
- Preserve Take/frame identities through content-floor validation and renderer catch-up; repeated pictures no longer rely on invalid linear clock-to-media extrapolation.
- Keep decoded marker observations reliable and distinguish packet decode order from presentation order.
- Defer fatal GPU encoder shutdown away from the encoding thread, avoiding a self-wait; verify clean failure followed by restart of the same encoder/output.
- Stop the replay buffer correctly when no timestamp has yet been produced.
- Select process-loopback audio by executable identity.
- Redact the WebSocket password in application-visible startup log callbacks; validate runtime identifiers and clean up owned runtime directories after failed startup.
- Fix Windows fast-build configuration for pristine builds, missing host-processor values, Qt host-tool argument parsing, required headers and patch ordering.

### Tests, build and documentation

- Add and expand contract, lifecycle, ordering, idempotence, concurrency, audio, lease, namespace, transition, shutdown, rollback and runtime-isolation tests.
- Exercise exact dual-codec canary and load/soak/recovery campaigns; preserve measured resource and latency overruns rather than relabeling them as passing capacity.
- Keep native assertions active in RelWithDebInfo builds. Transfer required libobs effect data with native test artifacts.
- Explicitly skip physical-GPU scheduler checks on a runner declared to have no physical GPU; retain execution on hardware hosts and the recorded local hardware evidence.
- Document DirectShow transport/lease operation, latency collection, canary operation, embedding, scene-switch protocol, accessibility and qualified optimization scope.
- Persist the approved AC-12/I14 amendment separating same-packet RTMP transport latency (AC-12a) from total command-to-egress latency (AC-12b).
- Preserve rejected optimization experiments and their measurements. Native asynchronous NVENC completion remains disabled by default after a worse measured p95; lower-B-frame alternatives were not promoted after quality regressions.
- Rewrite the complete product README, architecture, development and embedding guides; audit every component/package README and secondary runbook against the current code. Add a documentation index and a complete 52-patch libobs/fork inventory; retain approved ADRs and historical measurement values with clear status boundaries.
- Remove obsolete agent artifacts while retaining canonical proof archives.
- Complete independent ADR closure covering I1-I14 and applicable AC-01 through AC-14, with the effective amendment and extension disposition recorded.

### Measured results and release limits

- Same-observer x264 trials on the qualified Windows 1080p60 workload measured first changed decoded-image p95 at **45.897–45.947 ms before** and **33.045–37.982 ms after**, about **8–13 ms / 17–28% lower**, over 500 measured Cuts plus 500 warm-ups. This is measured decoder output, not physical-display latency.
- Audio validation retained monotonic AAC 48 kHz timestamps over 100 Cuts per codec. All 876 frames in the native/reference decoder comparison matched visible-plane hashes and PTS.
- Three local Twitch broadcasts totaling 245 seconds validated CEF composition, H.264 1080p60, non-silent AAC, public HLS audio/video decode and clean shutdown before release preparation.
- The integrated product revision passed pipeline 34161470883 and compliance 34161471011. Its CTest result was 20 passed, 2 physical-GPU skips and 0 failures. Release-tag validation is recorded separately by the release workflow.
- Preview audio and audio-follow-video are **not supported by this release's dual-lane contract**; the common Program audio route is the supported behavior.
- No universal NVENC decoded-latency gain, 4K qualification, physical-display bound, multi-camera capacity or seamless worker-handoff guarantee is introduced. WGC/CEF/NVENC resource costs remain workload-dependent.
- AC-12a retains the correlated same-packet transport gate. AC-12b is mandatory disclosed command-to-egress timing with no r2 threshold; the two must not be substituted for one another.
- Roll back the qualified CPU staging optimization with `PULSAR_RAW_CURRENT_READBACK=0`. Diagnostic/experimental switches do not imply production qualification.

### Upgrade notes

- Upgrade the client and chosen bundle together to 3.0.0. Use the **full** bundle for browser/CEF sources; the **light** bundle retains its documented reduced module set.
- Code that assumed configuration, recordings or WebSocket state lived beside the executable must use the returned `runtimeDir` or an explicit `PULSAR_RUNTIME_DIR`. Automatically owned runtime directories are temporary and cleaned up at shutdown; use an explicit directory for durable application-owned files.
- Concurrent instances must use their runtime identity and dedicated return names; a legacy DirectShow alias cannot be owned by multiple instances.
- Consumers of scene switching must honor admission/commit events, revisions and idempotency rather than treating request submission as proof of an On-Air change.
- Handle structured error/outcome fields and optionally subscribe to `onPrismLog`; retained legacy fields support existing diagnostic consumers.

### Complete commit inventory since v2.0.0b

The following 70 entries enumerate every reachable commit in `v2.0.0b..3ba9ab8`, oldest first. A squash commit can contain several changes; the thematic sections above summarize their delivered behavior. The 3.0.0 release commits add version metadata and the comprehensive README/secondary-documentation refresh described above; the inventory boundary remains the integrated product commit.

- [`1bd92e1`](https://github.com/ZabLaboratory/Pulsar/commit/1bd92e13dfaeeca3fac65cbe80862b61d8eab860) 2026-08-25 — docs: align Pulsar README with runtime
- [`ffdc7fe`](https://github.com/ZabLaboratory/Pulsar/commit/ffdc7fe0059c02e6f6c92f648a4bd9bf859d718a) 2026-08-25 — docs: keep Pulsar README product-neutral
- [`76a9ee7`](https://github.com/ZabLaboratory/Pulsar/commit/76a9ee7ea09061422a6e393b17eac87ae3a269c8) 2026-08-25 — chore: remove agent artifacts from Pulsar
- [`d46a4ac`](https://github.com/ZabLaboratory/Pulsar/commit/d46a4ac4b08f7f5ed8bf6ba8a2eec480ca36caf4) 2026-08-26 — feat(observability): instrument client and runtime failures
- [`1252c6e`](https://github.com/ZabLaboratory/Pulsar/commit/1252c6e6079f34d6331a8c45f8303e8524552b0c) 2026-08-28 — docs(adr): record Pulsar dual-lane capability decision
- [`b1c0b7c`](https://github.com/ZabLaboratory/Pulsar/commit/b1c0b7c536abefc5d8bdfa9f3bde39ca8e7de774) 2026-08-29 — feat(contract): add pulsar.scene-switch.v1 (#256)
- [`f408740`](https://github.com/ZabLaboratory/Pulsar/commit/f408740364b36e1f65a5b348de52ba9b70715df6) 2026-08-29 — fix(runtime): isolate concurrent Pulsar instances (#257)
- [`8a26b8a`](https://github.com/ZabLaboratory/Pulsar/commit/8a26b8a992a9b5a783078e83f719df53b2b107ed) 2026-08-29 — feat: add hot A/B frame-boundary scene lanes (#258)
- [`65c5d63`](https://github.com/ZabLaboratory/Pulsar/commit/65c5d630fc79615cacb9c1f8d920fe299daccacd) 2026-08-29 — fix(directshow): fail closed on ambiguous queue namespaces (#264)
- [`b92620c`](https://github.com/ZabLaboratory/Pulsar/commit/b92620cd8f819b225c9894ea8be1cfdc8d1f2dc1) 2026-08-29 — feat(telemetry): instrument dual-lane latency and SLOs (#246)
- [`a9642c3`](https://github.com/ZabLaboratory/Pulsar/commit/a9642c3ad2847fd2103ef7c836b90579670e07e3) 2026-08-29 — feat(audio): stabilize common Program route for dual-lane Cuts (#261)
- [`9b809d1`](https://github.com/ZabLaboratory/Pulsar/commit/9b809d15eba5c7953a00b0c79aaab3c6ab0dc363) 2026-08-29 — feat: add dual-lane scene switch runtime (#247)
- [`cd1ab25`](https://github.com/ZabLaboratory/Pulsar/commit/cd1ab2507f65b76ee11089127248806ab043ad3c) 2026-08-30 — test: persist exact scene switch lifecycle evidence (#247)
- [`df18628`](https://github.com/ZabLaboratory/Pulsar/commit/df1862810a0ed0b0fbfe59c0336708792408e0a8) 2026-08-31 — docs(adr): persist dual-lane AC-12 amendment (#269)
- [`a4f8fd3`](https://github.com/ZabLaboratory/Pulsar/commit/a4f8fd30ab5155400449fd8a8f56d89ba9593d71) 2026-08-31 — feat: integrate dual-lane core canary (#268)
- [`e0c3de5`](https://github.com/ZabLaboratory/Pulsar/commit/e0c3de5339f8121050b35f5e190397dac3bd04d5) 2026-09-01 — feat(pulsar): complete dual-lane canary and local build fastpath (#270)
- [`9fa54db`](https://github.com/ZabLaboratory/Pulsar/commit/9fa54db11fe53ef56ef7b7268a0f8e0a5a2c76bc) 2026-09-01 — feat(frontend): add dual-lane fade and stinger transitions (#250)
- [`1a6de30`](https://github.com/ZabLaboratory/Pulsar/commit/1a6de30a75b419dca3a4ebd4e42203168e22ded7) 2026-09-01 — perf(pulsar): tighten dual-lane timing and telemetry (#272)
- [`ecf927b`](https://github.com/ZabLaboratory/Pulsar/commit/ecf927b80d1c72e9853ff13c84ef4de6790d7603) 2026-09-01 — perf(pulsar): pipeline Program and Preview return telemetry (#273)
- [`b88f52d`](https://github.com/ZabLaboratory/Pulsar/commit/b88f52dd3b35a0b53b6215a3435292a8bca49c98) 2026-09-01 — perf(pulsar): elide idle PreviewReturn copies (#274)
- [`3d93eb6`](https://github.com/ZabLaboratory/Pulsar/commit/3d93eb6e4f540b7f16712ea18c395a3ef9d8f7e6) 2026-09-01 — perf(pulsar): elide idle ProgramReturn copies
- [`86343a2`](https://github.com/ZabLaboratory/Pulsar/commit/86343a28335f5620e23587cd95ddf04d15b6ec63) 2026-09-01 — fix(build): support pristine fastpath configuration
- [`aa8515e`](https://github.com/ZabLaboratory/Pulsar/commit/aa8515e5880fdd6dca9da92f877c3d01ac0275fd) 2026-09-01 — fix(build): resolve empty CMake host processor
- [`6d71783`](https://github.com/ZabLaboratory/Pulsar/commit/6d7178381c1a8d9b62c6ad8d60a9f4ed7687bb74) 2026-09-01 — fix(pulsar): harden atomic return queue
- [`62885f8`](https://github.com/ZabLaboratory/Pulsar/commit/62885f853c7459b716cb42dab5cf9c4655b2d6b6) 2026-09-01 — fix(pulsar): correct return queue ABI proof
- [`039e330`](https://github.com/ZabLaboratory/Pulsar/commit/039e3308b20d91e033e5a27d49b34b443ce37616) 2026-09-01 — perf(build): add guarded local runtime fastpath
- [`eeae3fe`](https://github.com/ZabLaboratory/Pulsar/commit/eeae3fe61a404ebb0b83176f7211faefaa459ac1) 2026-09-01 — test(build): guard local runtime fastpath
- [`e986a61`](https://github.com/ZabLaboratory/Pulsar/commit/e986a61b36e7523b14f2fbabee901cafd2e1b7f9) 2026-09-01 — docs(build): establish guarded fastpath workflow
- [`6717d6c`](https://github.com/ZabLaboratory/Pulsar/commit/6717d6c378bc34b7a9cee46ba915a6d553d7edaf) 2026-09-01 — feat(pulsar): add D3D11 return transport capability skeleton
- [`9415ecc`](https://github.com/ZabLaboratory/Pulsar/commit/9415eccd20d5f550d4d5849017561698e2034fb3) 2026-09-01 — feat(pulsar): implement opt-in D3D11 return transport
- [`d7b1e36`](https://github.com/ZabLaboratory/Pulsar/commit/d7b1e3619386d81d8e13fff878bab631548f1dfc) 2026-09-01 — fix(pulsar): regenerate D3D11 patch after return queue
- [`9ee5147`](https://github.com/ZabLaboratory/Pulsar/commit/9ee5147be81d620cafe1b96b2fb9b96bcf020253) 2026-09-01 — fix(pulsar): make D3D11 return patch compile
- [`9637d0d`](https://github.com/ZabLaboratory/Pulsar/commit/9637d0d1cb40e0521c3f2d1f60cfcfe4feaae116) 2026-09-01 — fix(pulsar): preserve CPU DirectShow observation path
- [`e252e1c`](https://github.com/ZabLaboratory/Pulsar/commit/e252e1cf29e4e18d3c863e8e9c63e1a743383aac) 2026-09-01 — fix(pulsar): gate D3D11 consumer on explicit transport
- [`9939957`](https://github.com/ZabLaboratory/Pulsar/commit/9939957536a4bab329b74a0c733001e5f36cefc5) 2026-09-01 — fix(pulsar): include D3D11 device interfaces
- [`af56612`](https://github.com/ZabLaboratory/Pulsar/commit/af56612cf0355c5e80446be71072fbaa1b9d9dbc) 2026-09-01 — fix(pulsar): enforce D3D11 opt-in inside ABI helpers
- [`e32ea00`](https://github.com/ZabLaboratory/Pulsar/commit/e32ea0082894fb57973727fc44deae6ad7607d02) 2026-09-01 — fix(pulsar): validate queue mapping before atomic reads
- [`da4222e`](https://github.com/ZabLaboratory/Pulsar/commit/da4222e64dc831ad8db52af1c2af0b254ac88012) 2026-09-01 — fix(win-dshow): use read-only atomic queue loads
- [`e803a8e`](https://github.com/ZabLaboratory/Pulsar/commit/e803a8e40dc12521b6a833deb10563e123b7a93d) 2026-09-01 — fix(win-dshow): accept committed shared queue views
- [`a858003`](https://github.com/ZabLaboratory/Pulsar/commit/a85800340507eda88331a2e8828eafcd685cf28e) 2026-09-01 — fix(win-dshow): keep NV12 return queue live during setup
- [`416c171`](https://github.com/ZabLaboratory/Pulsar/commit/416c1713368d5ae0c27968635f383d0c8d9d66e6) 2026-09-02 — perf(libobs): remove initial GPU encode frame delay
- [`4f87d5b`](https://github.com/ZabLaboratory/Pulsar/commit/4f87d5bf7db074dc2d45104052474af5a9f87dc6) 2026-09-02 — test(win-dshow): align read-only queue safety contract
- [`264bcd8`](https://github.com/ZabLaboratory/Pulsar/commit/264bcd80bbf7c0fc8c168e26b8ac714be90a1f82) 2026-09-02 — merge: integrate ProgramReturn D3D11 transport
- [`bf22c56`](https://github.com/ZabLaboratory/Pulsar/commit/bf22c56ab209ca0deda8ba4a8fb8ad54af543b87) 2026-09-02 — fix: persist DirectShow telemetry and bootstrap patch (#275)
- [`e35c400`](https://github.com/ZabLaboratory/Pulsar/commit/e35c4008d3f028f8c18ae06acda1bcbe0cd8d20e) 2026-09-02 — fix(audio): target process loopback by executable
- [`33934ed`](https://github.com/ZabLaboratory/Pulsar/commit/33934edb5ec14abe2c62716c4ccbc78ab29552a1) 2026-09-02 — fix(libobs): make pipeline telemetry counters atomic
- [`5309f46`](https://github.com/ZabLaboratory/Pulsar/commit/5309f460df9a2b1295a32fda0ec7612d0797a4cb) 2026-09-02 — test(pulsar): reject unproven telemetry tuning candidate
- [`69d51f2`](https://github.com/ZabLaboratory/Pulsar/commit/69d51f2bd0c4a794ddfc029bafd9e21c59e2a3f3) 2026-09-02 — fix(win-dshow): move return lease polling off frame path
- [`c9cdfa9`](https://github.com/ZabLaboratory/Pulsar/commit/c9cdfa9b00aeb2de39860e21ed406548f9e70e32) 2026-09-02 — perf(win-dshow): bulk-copy tight NV12 return planes
- [`99907bc`](https://github.com/ZabLaboratory/Pulsar/commit/99907bc3d975ae554567b8ae379fb8371773fb84) 2026-09-02 — fix(win-dshow): make lease patch stack-safe
- [`662006e`](https://github.com/ZabLaboratory/Pulsar/commit/662006efc8f2ffba6ad104feb9f85742b8aad2b6) 2026-09-02 — build(windows): allow external upstream build directory
- [`d5b0b3d`](https://github.com/ZabLaboratory/Pulsar/commit/d5b0b3d7be566d7dc8c514facca049591075d3f4) 2026-09-02 — feat(telemetry): add bounded encoder stage signals
- [`8203dc2`](https://github.com/ZabLaboratory/Pulsar/commit/8203dc2b361965da813f407d78aefb7203b8bc67) 2026-09-02 — fix(telemetry): gate callback registration by selector
- [`2a746be`](https://github.com/ZabLaboratory/Pulsar/commit/2a746be2c63060c0a33eba6e2f969a2024777464) 2026-09-02 — test(telemetry): cover selector callback cases
- [`2b0ad28`](https://github.com/ZabLaboratory/Pulsar/commit/2b0ad2879ce3b6469e3d29f2bf10d70fc3226b08) 2026-09-02 — fix(telemetry): declare selector state for MSVC
- [`737c392`](https://github.com/ZabLaboratory/Pulsar/commit/737c392f96b69f82c93e2f134090341c88bca7da) 2026-09-03 — fix(probe): propagate d3d11 return transport opt-in
- [`aab3c56`](https://github.com/ZabLaboratory/Pulsar/commit/aab3c56abde42c86a4cea1baadfd4036d51c76a9) 2026-09-03 — fix(win-dshow): report d3d11 fallback state on empty reads
- [`8ad1bd3`](https://github.com/ZabLaboratory/Pulsar/commit/8ad1bd33c2d46e8f59ecb001744a774436ed526f) 2026-09-03 — perf(win-dshow): move lease polling off frame path
- [`87f9e4c`](https://github.com/ZabLaboratory/Pulsar/commit/87f9e4c8306faa5e333069f21008e9e4c1a2bb8d) 2026-09-03 — chore(win-dshow): order lease watcher patch after telemetry
- [`1e7cfb8`](https://github.com/ZabLaboratory/Pulsar/commit/1e7cfb87b0cc153653b13a495f2dd6db4154e2eb) 2026-09-03 — test(win-dshow): follow lease watcher patch ordering
- [`995607f`](https://github.com/ZabLaboratory/Pulsar/commit/995607f66cfe97831d0b0e29a05439f0560f3c28) 2026-09-03 — build(windows): include frontend API in fastpath
- [`d81192d`](https://github.com/ZabLaboratory/Pulsar/commit/d81192d00c009306e797f95d10290b7673f3d81a) 2026-09-03 — build(windows): include D3D11 in fastpath
- [`4da491c`](https://github.com/ZabLaboratory/Pulsar/commit/4da491c791b46e9ccf5c8a2a3b88c9aa4bf55488) 2026-09-03 — perf(libobs): expose interleaver contention telemetry
- [`8930b2a`](https://github.com/ZabLaboratory/Pulsar/commit/8930b2a9498d2fd36986e452482957c3bd87a742) 2026-09-03 — perf(nvenc): lower ULL output delay safely
- [`a95aaf5`](https://github.com/ZabLaboratory/Pulsar/commit/a95aaf5eeb69b48f89f233795700ca729016dafe) 2026-09-04 — perf(pulsar): finalize dual-lane soak and recovery
- [`1b34af4`](https://github.com/ZabLaboratory/Pulsar/commit/1b34af4c8c42126b6776da5cd524cc617a7c9932) 2026-09-04 — perf(pulsar): preserve hot lane activation on cuts
- [`5f72a56`](https://github.com/ZabLaboratory/Pulsar/commit/5f72a569ecd5acb4ab328f865274281cdd50157e) 2026-09-05 — docs(ux): specify T-bar Preview/On-Air accessibility (#251) (#285)
- [`68e1e8d`](https://github.com/ZabLaboratory/Pulsar/commit/68e1e8db49f4fdaec6a113adc04c5d51bd2f9e66) 2026-09-05 — test(ux-251): add accessible dual-lane consumer harness (#286)
- [`ad2c290`](https://github.com/ZabLaboratory/Pulsar/commit/ad2c290bb7ab1f73edc68add30fc31d35a577adc) 2026-09-05 — docs(contract): descope preview audio AFV for r2 (#287)
- [`3ba9ab8`](https://github.com/ZabLaboratory/Pulsar/commit/3ba9ab8d21eed9f29009fcb6b7b9674643402236) 2026-09-07 — perf: reduce decoded-frame latency on qualified Windows readback (#288)

## [2.0.0] - 2026-08-25

### Changed

- Publish the local Pulsar runtime and full bundle as Pulsar 2.0.0.
- Keep launch/prewarm activation pinned to the verified release artifact digest.


### Release diff summary

- Range: `v1.8.3..v2.0.0`.
- Complete ancestry: 6 commits.
- Diffstat: 22 files changed, 211 insertions(+), 1181 deletions(-)

### Complete commit inventory

- `f996309` 2026-08-25 - fix(runtime): preserve GPU CEF rendering
- `31315dd` 2026-08-25 - build(upstream): retire integrated patches
- `e70fdad` 2026-08-25 - fix(ci): require hardware for accelerated CEF proofs
- `1911b3b` 2026-08-25 - fix(ci): pin resolvable FFmpeg for GPU gates
- `71cd08a` 2026-08-25 - ci: use available FFmpeg release
- `cddbf47` 2026-08-25 - release(pulsar): 2.0.0
## [Unreleased]

## [1.8.4] - 2026-08-25

### Fixed

- Preserve Chromium/CEF GPU acceleration for Solar offscreen rendering instead
  of forcing `--disable-gpu` and `--disable-gpu-compositing`; D3D11 shared
  textures remain the primary browser-source path.
- Keep the last valid software frame when an accelerated-paint callback cannot
  open a shared texture, avoiding a black frame without disabling acceleration.
- Apply the local WebRTC candidate policy to both the CEF command line and the
  global request context so peer cameras resolve inside Pulsar browser sources.
- Advance the embedded OBS/Pulsar upstream to the signed local-runtime merge
  that registers Program Return and the required runtime modules.

## [1.8.0] - 2026-08-10

### Added

- **Go-live failure diagnosability** (ADR-005, RC1-RC24; unblocks
  `ZabLaboratory/Prism#688`, gated on this release per ADR-005 §3.7 — the
  consumer only adopts the event/verdict path after this bundle is published
  and bumped, per this runbook). Pulsar stops being a black box when a
  broadcast fails to start:
  - **Durable, typed, redacted log handler** (§3.1-3.2, PR #192) replaces
    stdout-only logging. Four levels, one line per event, written under
    `%LOCALAPPDATA%\Pulsar\logs\` with size/count/age rotation
    (`PULSAR_LOG_MAX_BYTES` / `_MAX_FILES` / `_MAX_AGE_DAYS`) and a two-layer
    redactor covering stream keys, ingest URLs and session passwords in any
    position on the line (RC9, RC10, RC16).
  - **`PULSAR_SESSION <id>` correlation line + field** (§3.3, PR #198) on
    every log line and every `pulsar:*` event, so a Pulsar log and a
    consumer log join on one key.
  - **`pulsar:OutputFailed` now carries a structured `reason_class`** (§3.4,
    PR #193) instead of forcing the consumer to regex-classify libobs
    strings.
  - **`pulsar:OutputAttemptSettled` is the authoritative attempt verdict**
    (§3.5, PR #196, refs #186) — `outcome` + `reason_class` + retry
    authority, decoupled from log scraping.
  - **Diagnostic extraction request** (§3.6.1) — path, per-level counters,
    known-output state and the last `N` `WARN`/`ERROR` lines, served from the
    in-memory buffer (no re-read, no arbitrary path), `N` server-capped;
    content-bearing fields refuse to serve outside loopback bind with an
    explicit error, never a silent empty/truncated answer.
  - **Write circuit-breaker request** (§3.6.2) — stops file logging hot
    without a restart; deliberately one-way (no resume without restart), the
    stop itself is the last logged line before close. Rollback lever for R1:
    the only way to cut an in-progress leak without pulling the antenna.
  - **`docs/runbooks/diagnose-a-failed-go-live.md`** (§3.9, PR #200) — a
    reader outside the campaign qualifies RC6/RC7 without opening the log
    file (RC15).
- **Selectable recording container + declared marker support** (#166,
  ADR Prism 028 §3.5 B5/B6). `PULSAR_RECORD_CONTAINER` (`mp4` default, or
  `mkv`) picks the recorder's container once at boot; the choice applies to
  the first file's extension *and* every file `SplitRecordFile` produces
  afterwards, from a single point of truth — a partial update would archive a
  mix of containers mid-stream. `pulsar:GetCapabilities` now declares
  `capabilities.record_container` (`boot-fixed`, read off the recording
  output's own settings) and `capabilities.record_markers` (`read-only`,
  `split_file`/`add_chapter`, read off the recording output's registered id
  rather than probing the procs — probing would actually arm a split or write
  a chapter on an active recording). `CreateRecordChapter` keeps refusing
  unconditionally: the recording output is `ffmpeg_muxer`, which never
  registers `add_chapter` (that lives on `mp4_output`/Hybrid MP4, a separate
  architecture decision, out of scope here). `@clodocapeo/pulsar-client`:
  `PulsarCapabilities.recordContainer` / `.recordContainers` / `.recordMarkers`.
- **The monitoring device is now choosable, not just bound** (#173). v1.7.0
  made monitoring *work* by binding `"Default"`/`"default"` at boot; it left
  the operator on whatever Windows calls default, which in a control room is rarely
  the right pair of headphones. Two vendor requests answer that:
  `pulsar:GetMonitoringDeviceList` (playback devices enumerated from the
  machine at call time, `default` at the head) and
  `pulsar:SetMonitoringDevice` (`device_id`). A device id the machine does not
  enumerate is refused **by name** — `obs_set_audio_monitoring_device()` stores
  any non-empty pair and returns `true`, so an unchecked id would be a bind
  into silence — and a successful write is reported only after
  `obs_get_audio_monitoring_device()` reports it in force.
- **`capabilities.audio_monitoring.device_selectable`**: consumers holding a
  captured manifest fixture must re-capture. The field is `true` only where the
  requests can honour a selection; an **absent** field (a pre-#173 Pulsar) is a
  silence, not a `false`, and a consumer must not offer a selector on it.
- `@clodocapeo/pulsar-client`: `audio.listMonitoringDevices()` /
  `audio.setMonitoringDevice(id)`, plus `MonitoringDevice` /
  `MonitoringDeviceList` types and `AudioMonitoringCapability.deviceSelectable`.

### Fixed

- **`obs-websocket/config.json` restricted to the current user, then hardened
  against a pre-creation race** (§3.0, issue #181: PR #191 restricts the
  ACL, PR #194 moves creation to `CREATE_NEW` + a pre-built DACL so a local
  account cannot pre-create the directory and inherit write access to the
  session password before Pulsar seeds it).
- **`IsDebugEnabled()` fails closed when `_config` is null** (issue #177, PR
  #178, RC17) — no request payload is logged on a boot that never received
  config, independently of #177's own status.
- **Cross-DLL secret registration for log redaction** (PR #199) — plugins /
  filters outside `pulsar-headless` can now register a secret into the
  redactor instead of it only covering values known to the core.

### Security

- **R10 (ADR-005 Amendment 1, accepted 2026-08-10)** — the `obs-websocket/`
  directory DACL is re-hardened by handle at every boot
  (`harden_directory_dacl()`, self-healing) rather than refusing a
  pre-existing writable directory outright. Accepted under the precondition
  that Pulsar is deployed embedded, per-user (Prism's actual deployment
  shape) — a shared/machine-wide install path (e.g. `%ProgramFiles%`) must
  cite R10 and clear Bastion explicitly before merge. Residual: a local
  account that pre-creates and owns `obs-websocket/` keeps `WRITE_DAC` and
  can race the config seed between its atomic publish and
  `obs-websocket`'s read — impact is RPC v5 authentication bypass, not
  password disclosure (the file DACL still holds). Deeper hardening tracked
  separately, `#201`.

## [1.7.0] - 2026-08-03

Headphone monitoring works for the first time. `SetInputAudioMonitorType`
existed since day one and always answered `Success()` with a genuine
source-level flag change — but nothing in this tree ever called
`obs_set_audio_monitoring_device()`, so no monitoring OUTPUT device was ever
bound and the audio reached no headphones. The capability manifest has
documented this as `audio_monitoring: read-only` since #143/PR #146;
consumers built their UI against that regime.

- **`pulsar-headless` now binds the default monitoring device at boot**
  (`obs_set_audio_monitoring_device("Default", "default")`, right after
  `obs_reset_audio()` succeeds, before obs-websocket registers a single
  request handler). `"default"` is libobs's own dynamic-follow-the-OS-default
  id — the same value OBS Studio's GUI writes from Settings → Audio →
  Advanced; a headless service with no such dialog binds it once instead.
- **Consumers holding a captured manifest fixture must re-capture** (`npm run
  manifest:capture` on Prism, ADR 027 RC 9): `capabilities.audio_monitoring`
  flips from `{applicability: "read-only", device_bound: false}` to
  `{applicability: "live", device_bound: true, device_id: "default",
  device_name: "Default"}`. Any UI that hid or disabled a monitoring control
  on the strength of the read-only regime should re-enable it — the knob now
  reaches a pair of headphones.
- Verified at runtime against the built binary (not a code-review-only
  change): `GetCapabilities` was queried over a live obs-websocket session
  and confirmed the block above.

## [1.6.0] - 2026-07-29

Minor: three merges since 1.5.0 — `split_file` delegated to the record output
(#170), real multi-track audio (#171), and `nv-filters` reinstated behind a
capability gate (#172). Additive on the wire, but the capability manifest
changes shape again and one advertised request stops being a guaranteed
failure.

- **Consumers holding a captured manifest fixture must re-capture** (`npm run
  manifest:capture` on Prism, ADR 027 RC 9): `capabilities.audio_tracks` gains
  `tracks`, and a new `capabilities.nv_filters` block appears. Both are purely
  additive; a red `manifest:check` after this bump is the inclusion guard
  working, not a regression.
- **`SplitRecordFile` now succeeds.** It was advertised and stubbed to an
  unconditional `false` in the fork; a consumer that treated its refusal as
  "recording never splits" will see a new file appear and a
  `RecordFileChanged` event. Automatic split thresholds stay at `0` — the only
  trigger is an explicit request. **`CreateRecordChapter` still always fails**
  on this build (`ffmpeg_muxer` exposes no `add_chapter`), but now says why.
- **Audio defaults are unchanged.** Every `PULSAR_AUDIO_*` default reproduces
  the previous single-encoder wiring exactly (one encoder, track 1, slot 0, on
  all three outputs); multi-track only exists for an operator who asks for it.
- **The `full` bundle grows `nv-filters` again**; `light` keeps it stripped.
  No NVIDIA SDK or model file is redistributed — with no SDK on the host, the
  ordinary case, the module refuses to load and neither of its loaders ever
  executes. The DLL-search hardening (absolute `LoadLibraryExW`, non-writable
  SDK directory checked against the kernel) only reaches an operator once this
  artefact is installed. Rollback: `docs/runbooks/nv-filters-rollback.md`.

### ✨ Added

- **`SplitRecordFile` really splits the recording (#169, ADR Prism 028 §3.5).**
  `obs_frontend_recording_split_file` and `obs_frontend_recording_add_chapter`
  were stubbed to an unconditional `false` in the fork: both requests were
  advertised and could only fail. They now delegate to the recording output's
  proc handler, as upstream does. The record output is started with
  `split_file` on (plus the `directory`/`format`/`extension` keys the muxer
  needs to name the next file); both automatic thresholds stay at `0`, so
  nothing splits by itself — the only trigger is an explicit `SplitRecordFile`,
  and the switch is announced by `RecordFileChanged`.
- **Real multi-track audio** (`#168`, ADR Prism 028 §3.5). `PULSAR_AUDIO_TRACKS`
  creates N `ffmpeg_aac` encoders — one per libobs mixer index — with per-track
  bitrates (`PULSAR_AUDIO_BITRATE_<n>`), and
  `PULSAR_{STREAM,RECORD,REPLAY}_AUDIO_TRACKS` choose which tracks each of the
  three outputs carries. Every default reproduces the previous single-encoder
  wiring exactly (one encoder, track 1, slot 0, on all three outputs).
- `pulsar:GetAudioTracks` — per output, the encoder bound at each slot and the
  **track** it pulls from (the encoder's mixer index, not the slot index).
- `pulsar:MeasureAudioTrackFlow` — bounded measurement of the audio actually
  flowing on each mix, i.e. what each track's encoder is fed. The only read that
  tells *routed* from *consumed*; the input's mixer bits cannot (`#157`).
- `capabilities.audio_tracks.tracks` — which tracks the streaming output carries,
  not merely how many.
- **`nv-filters` is back in the `full` bundle, behind a capability gate**
  (#167, Prism ADR 023 Amendment 3). The NVIDIA Audio/Video Effects filters
  ship again in the `full` variant — the one Prism embeds; `light` keeps
  them stripped. **No NVIDIA SDK or model file is redistributed** — the SDK
  stays a dependency of the host machine.
  - The module **refuses to load** unless a probe finds a validated SDK
    directory, the DLLs, the version minima (VFX ≥ 0.7.6, AFX ≥ 1.6.1.2) and
    the three `.trtpkg` models. With no SDK — the ordinary case — neither of
    its loaders ever executes.
  - A directory is validated only if it is **not writable by the account
    Pulsar runs as** — tested against the kernel, not asserted — and the
    VFX default-install root comes from `SHGetKnownFolderPath`, never from
    `%ProgramFiles%`, which the parent process chooses.
  - Every SDK load is now `LoadLibraryExW(<absolute path>, NULL,
    LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32)`,
    replacing three bare-name `LoadLibrary()` calls that Windows answered
    from `pulsar.exe`'s own directory first. The CUDA driver library comes
    from System32.
  - New manifest entry `capabilities.nv_filters` (`read-only`, additive — no
    `version` bump) publishing that probe: presence, versions read off the
    files, models, and whether the module actually loaded. An unreadable
    version is reported **absent**, never assumed sufficient.
  - New CTest gate `pulsar-nv-probe`: proves with fixture DLLs, **no GPU and
    no SDK**, that a homonym dropped in the application directory is not
    loaded — first level *and* transitive import.
  - Rollback is written down: `docs/runbooks/nv-filters-rollback.md`.

### 🔧 Changed

- **`SplitRecordFile` / `CreateRecordChapter` refusals name their cause
  (ADR Prism 026 §3.2).** The frontend publishes the reason on the record
  output (`obs_output_set_last_error`) and the request reads it back verbatim,
  replacing upstream's generic "verify that …" advice.
  **`CreateRecordChapter` still always fails on this build** — and now says
  why: chapter markers exist only on OBS's hybrid-MP4 output, while Pulsar
  records through `ffmpeg_muxer`, which does not expose `add_chapter`.
- `pulsar:SetVideoSettings`'s `audio_bitrate` now patches **every** audio encoder
  the streaming output carries (`audio_tracks_updated` reports the count), instead
  of slot 0 alone.
- `SetInputAudioTracks`'s output oracle (`#157`) reads each bound encoder's mixer
  index instead of its slot index. With non-contiguous routing the two differ, and
  the slot-based read would refuse a bound track while accepting an unbound one.

## [1.5.0] - 2026-07-28

Minor: everything here is **additive on the wire** — a fourth destination kind,
a fifth `GetCapabilities` block — with one deliberate behaviour change and one
security pin that a consumer must know about.

- **Consumers holding a captured manifest fixture must re-capture** (`npm run
  manifest:capture` on Prism, ADR 027 RC 9): `capabilities` gains
  `graphics_adapters` and `output_scales`, and `destination_kinds` gains
  `youtube`. A red `manifest:check` after this bump is the inclusion guard
  working, not a regression.
- **`SetInputAudioTracks` now fails where it used to lie.** Enabling a track no
  encoder of the streaming output consumes answers `InvalidResourceState` (604)
  and applies nothing, instead of reporting a success that carried no audio.
- **Consumers must upgrade for the browser pin.** `webpage_control_level` is
  forced to `None` in the binary, so an operator on a ≤ 1.4.0 bundle keeps
  handing `window.obsstudio` to every page loaded in a browser source — the
  mitigation is installing this artefact, not merging #158.

### ✨ Added

- **`youtube` is a first-class destination kind, server-pinned to RTMPS
  (#162, ADR 010 §3.3 R1).** `CreateDestination` now accepts four kinds
  instead of three; `youtube` follows the exact contract of `twitch` — an
  `rtmp_output`, key required, and an ingest URL that is a **constant of this
  binary** (`rtmps://a.rtmps.youtube.com:443/live2`, the primary server of the
  `YouTube - RTMPS` entry in upstream's `rtmp-services/data/services.json`).
  The caller's `url` is never read; `GetDestinations[i].url` reads back the
  pinned value. `capabilities.destination_kinds` picks it up on its own — the
  list is walked from the enum, not held in a table.

  The pinned-vs-caller-supplied split now lives in one place,
  `pinned_ingest_url()`, read by both `ensure_output()` and
  `on_create_destination()` instead of being spelled inline twice: adding a
  platform kind to the enum and forgetting it at the dispatch point — i.e.
  letting a named-platform stream key flow to a client-supplied ingest — is
  now structurally impossible. The anti-cleartext `static_assert` is factored
  (`is_rtmps_literal`) and applied to both constants, because the same
  `services.json` ships two cleartext YouTube hosts and a persistent YouTube
  key is a long-lived bearer credential. **Kick is deliberately absent**: its
  ingest is per-channel (`stream.url` returned alongside `stream.key`), no
  fixed base is documented, so no constant is invented. `rtmp_custom` remains
  the escape hatch for a caller who wants to choose its own server with its
  own key. Documented in `docs/PROTOCOL.md`, *Destination kinds*; client
  vocabulary updated in `@clodocapeo/pulsar-client` (`DestinationKind`).

- **`GetCapabilities` declares the graphics adapters and the admitted output
  scales (#159, ADR Prism 027 Amendment 1).** Fifth manifest block, additive
  like the four before it: `capabilities.graphics_adapters` (`read-only`) lists
  every adapter `gs_enum_adapters()` reports with the **index**
  `obs_video_info.adapter` is expressed in, plus the active one;
  `capabilities.output_scales` (`boot-fixed`) publishes the canvas and the
  output resolutions this binary can actually establish. Both close a decree on
  the consumer side — Prism pinned adapter `0` without ever asking which exist,
  and assumed the canvas was always the output.

  Neither is a table held in Pulsar: the adapters come from libobs' own
  enumeration, and the scale set is **derived** from what the binary can
  establish (`reset_video()` sets base and output from one `PULSAR_RESOLUTION`,
  `SetVideoSettings` refuses `width`/`height` hot, nothing calls
  `obs_encoder_set_scaled_size()`), so it grows by itself the day a downscale
  path lands rather than being widened by hand. A value that cannot be read is
  omitted, never replaced. A client that ignores the block is unaffected.
  Documented in `docs/PROTOCOL.md`, *Adapters and output scales*; gated on the
  emitter's side by `scripts/probe-manifest-adapters-scales.py` (offline probe
  suite), which also cross-checks the block against `GetVideoSettings` on the
  same running instance.

### 🐛 Fixed

- **`SetInputAudioTracks` no longer reports an effect it does not have
  (#157, ADR Prism 028 §3.2 / 026 §3.2).** Enabling a track that no encoder
  of the streaming output consumes now fails with `InvalidResourceState`
  (604) and applies nothing, the `comment` naming the tracks requested and
  the tracks actually bound — both read off libobs. It used to answer
  success while nothing carried the audio.

  **Behaviour change, not a regression:** an operator who enabled track 2+
  used to see a success and no audio; they now see an error. The oracle is
  the output's encoder slots (the walk already published as
  `capabilities.audio_tracks.bound`), **not** the input — `obs_source_set_audio_mixers`
  writes the mixer bit whatever the output carries, and libobs defaults every
  fresh source to all six tracks enabled, so an input-side check would have
  confirmed the lie. Disabling a track still succeeds, and **real multi-track
  output is not delivered here**: the streaming output still binds a single
  audio encoder, at slot 0.

### 🔒 Security

- **`webpage_control_level` pinned to `None` on every browser source, and a
  retired page is now really destroyed (#158, ADR Prism 028 §3.2).** A page
  loaded in a browser source runs inside the broadcast process, and obs-browser
  handed it `window.obsstudio` at the fork's default level (`ReadObs`) — enough
  for a partner overlay, a sponsor widget or any third-party page to read this
  process's streaming / recording / replay-buffer / virtual-cam status. The
  level is now pinned explicitly on every path that can hand obs-browser a
  settings object — `pulsar-scene:SetCaptureSource`, the v5 `CreateInput`, and
  the v5 `SetInputSettings` (both `overlay` branches: pinning only at creation
  would be self-cancelling, since that request re-writes the same key on a live
  source and `overlay=false` clears the settings first). The v5 pin
  **overrides** an explicit request rather than honouring it — the vector is a
  settings blob nobody chose (an imported scene collection, an overlay template
  copied from an OBS profile), not a hostile client. And
  `DEFAULT_CONTROL_LEVEL` is `None` so a collection loaded from disk inherits
  the same floor. Second half, same surface: `SetCaptureSource` now sweeps the
  Pulsar-managed capture items out of **every** scene, not just the current
  frontend one — a browser source stranded on a scene the operator had left
  used to keep its CEF browser, its JS state and its network access alive for
  the rest of the session. Behaviour for the operator is unchanged: nothing in
  Zab reads `window.obsstudio`, and the active capture source still keeps its
  JS state across a program-scene change (`shutdown = false`), because Pulsar
  composes cuts inside the page. Written up in `docs/PROTOCOL.md`, *Browser
  sources — control level and lifecycle*; gated by
  `scripts/check-webpage-control-level.py` (lint) and
  `scripts/probe-webpage-control-level.py` (offline probe suite).

## [1.4.0] - 2026-07-28

Minor: no `pulsar:*` request changed shape and no env var was renamed, but the
release **changes what the bundles contain and what `PULSAR_VIDEO_PRESET`
accepts on QSV**, so it is not a silent patch. `nv-filters` is gone from both
zips — `GetCapabilities.capabilities.filters` no longer lists its entries, so a
consumer holding a captured manifest fixture must re-capture (`npm run
manifest:capture` on Prism, ADR 027 RC 9). The QSV preset whitelist is now the
encoder's own `TU1..TU7` instead of the three aliases that were written to a key
`obs-qsv11` does not register.

**Consumers must upgrade — the source merge is not the mitigation.** NS1 is a
DLL-planting surface in the process that holds the Twitch stream key: it stays
open on every operator still running a ≤ 1.3.0 bundle, because the DLL is
removed at *packaging* time. Closing it means installing
`@clodocapeo/pulsar-bundle-full@1.4.0` (or `-bundle`), not merging #153.

### 🔒 Security

- **`nv-filters` dropped from both bundles (NS1).** The NVIDIA Audio/Video
  Effects plugin resolves its two SDKs by bare name at module load —
  `LoadLibrary(L"NVAudioEffects.dll")` / `nvcuda.dll`
  (`upstream/plugins/nv-filters/nvafx-load.h:305,307`) and
  `LoadLibrary(L"NVVideoEffects.dll")` / `NVCVImage.dll`
  (`nvvfx-load.h:689,690`), the directory coming from the environment Pulsar
  inherits from its embedder. Anything that can poison that environment gets
  code execution inside the process that holds the Twitch stream key, on every
  boot, whether or not the operator ever uses an NVIDIA effect. Same motive as
  the `obs-vst` strip, so the same remedy: `'nv-filters'` joins
  `$baseStrippedPlugins` in `scripts/package-win.ps1`, removing both the DLL
  and `data/obs-plugins/nv-filters/` from the light and full zips.

  No functional loss: the module is a self-contained set of optional filters,
  referenced nowhere else in the tree (`obs-filters`' NVAFX noise-suppression
  branch is behind `LIBNVAFX_ENABLED`, a define applied to the `nv-filters`
  target alone — `upstream/plugins/nv-filters/CMakeLists.txt:10,17` — so it is
  not compiled into the plugin we keep). `obs-nvenc` is untouched: NVENC ships
  as before.

### 🐛 Fixed

- **`PULSAR_VIDEO_PRESET` was a no-op on QSV, and unreadable there too.** The
  boot setter wrote the preset to the obs_data key `"preset"` for every family;
  `obs-qsv11` registers no such key — its knob is `target_usage`
  (`upstream/plugins/obs-qsv11/obs-qsv11.c:390`), values `TU1..TU7`
  (`QSV_Encoder.h:89`), default `TU4`. Every QSV spawn therefore encoded at TU4
  whatever the env var said, silently: nothing logged, and `GetVideoSettings`
  — which read only `"preset"` — answered `""`, so the lie was invisible from
  the wire as well.

  The preset set now carries the **property name** per family, and QSV's set is
  the encoder's own seven levels (`TU1..TU7`, default `TU4`) instead of the
  three aliases `speed`/`balanced`/`quality` written against the wrong key. That
  set is exactly what `capabilities.encoder_families` publishes from the same
  libobs property list (#148), so the boot whitelist and the manifest agree
  without either copying the other. Input matching is case-insensitive but the
  value applied — and reported — is the canonical spelling the manifest lists.
  `on_get_video_settings` reads the preset through `kPresetPropNames`
  (`preset` / `preset2` / `target_usage`) instead of the single hardcoded name.

  Proof: `scripts/probe-qsv-preset.py` asserts the boot→`GetVideoSettings`
  round-trip (x264 everywhere; QSV with a value that is *not* the encoder
  default, so a spawn that ignored the env var fails). **QSV needs an Intel QSV
  device: no runner in the fleet has one** (and `patches/0002` disables
  `obs-qsv11` outright when ATL is absent), so those legs print a named partial
  rather than a pass. The hardware-free half —
  `scripts/check-qsv-preset-contract.py`, wired into `lint` — pins the property
  name, the seven values and the default against `obs-qsv11`'s own source, and
  fails the day either side drifts.

- **`PULSAR_VIDEO_PRESET` was a no-op on NVENC too — including `jim_nvenc`, the
  id tried *first*.** Same class of bug as the QSV one above, found while fixing
  it, but the split is *inside* a family rather than between families: the knob
  is `"preset"` on the 31.0+ encoder (`obs_nvenc_h264_tex`,
  `upstream/plugins/obs-nvenc/nvenc-properties.c:142`) and `"preset2"` on the
  pre-31.0 compat shims (`jim_nvenc`, and `ffmpeg_nvenc` — the same compat
  object re-registered under the old id, `nvenc-compat.c:183`/`:397`). A single
  per-family name could not be right for all three.

  On the compat path, writing `"preset"` was worse than inert:
  `migrate_settings()` (`nvenc-compat.c:20`) copies `"preset2"` **over**
  `"preset"` before rerouting, so the encoder ran at `preset2`'s own default
  `p5` whatever the env var said. Since `resolveEncoderId` prefers `jim_nvenc`
  ahead of `obs_nvenc_h264_tex`, this was the *live* path on any build carrying
  the compat shims — not a corner case. The values (`p1..p7`) and default (`p5`)
  are identical on both sides, so only the name differed, which is why it was
  silent from the wire as well.

  The boot setter now resolves the preset property name **per encoder id**
  (`presetPropForId`) instead of per family. The read side needed no change:
  `kPresetPropNames` already carried `preset2`.

  Proof: `scripts/check-nvenc-preset-contract.py`, wired into `lint` and
  hardware-free (**no NVIDIA GPU required or used**). It reads the two property
  names, the value set and the default out of `obs-nvenc`'s own source, then
  asserts that *every* id `resolveEncoderId` can select would be written the
  name its own plugin reads. It fails on the pre-fix tree naming `jim_nvenc` and
  `ffmpeg_nvenc`, and on a partial fix that covers only `ffmpeg_nvenc`.

## [1.3.0] - 2026-07-28

Minor: the release is **additive** — no `pulsar:*` request was removed or
changed shape, no env var renamed. `GetCapabilities` grew a versioned manifest
alongside the four fields it already answered, and `capabilitiesFromWire` keeps
mapping a pre-`version` response unchanged.

**Consumers must upgrade to read the manifest.** `@clodocapeo/pulsar-client`
1.2.2 has no `version` / `capabilities` / `regimes` in
`WireGetCapabilitiesResponse`, so a 1.2.2 parser silently drops the whole
manifest off the wire even when the binary sends it: the C++ merge alone is
**not** the delivery.

### ✨ Added

- **The capability manifest declares what each encoder family offers** (#142,
  ADR Prism 027 §3.3 bloc 1). `capabilities.encoder_families` lists, for every
  family this build actually enumerates, its presets, H.264 profiles,
  rate-controls, keyint window and its own bitrate window. Prism decreed those
  presets from a table marked "hardcoded until the Pulsar C++ work lands" while
  `PULSAR_VIDEO_PRESET` had been read at boot all along — the capability was
  paid for and invisible.

  Every value is **read from that family's libobs properties** (the bound
  encoder's own properties for the active family, the registered id's for the
  others). Nothing here is a list of encoder values held in Pulsar's source: the
  only literals are the libobs property names the same knob goes by across
  plugins (`preset` / `preset2` / `target_usage`). A field the encoder does not
  advertise is omitted, and **a family the binary does not register produces no
  entry at all** — no fabricated block for an encoder that was not compiled in.

  The whole block is **`boot-fixed`**: that is the fact, not a limitation to fix
  later. Making the preset hot-settable is explicitly out of scope (§3.5).
  Profiles, rate-controls and both windows are intersected with what the boot
  setter accepts, so the manifest can only narrow. Presets are deliberately not
  intersected — the boot whitelist is a per-family table this block exists to
  stop duplicating, and it is wrong for QSV (whose knob is `target_usage` with
  values `TU1..TU7`), so narrowing by it would publish an empty set for a family
  that has seven presets. That mismatch is Pulsar's, not the manifest's, and is
  tracked separately.

- **The capability manifest declares its inventories and its colorimetry**
  (#144, ADR Prism 027 §3.3 blocs 3 et 4). `GetCapabilities` now answers which
  **filters are registered** (`obs_enum_filter_types`), which **source kinds**
  can be instantiated (`obs_enum_input_types`), which **destination kinds** this
  binary can actually serve (the `DestinationKind` enum, gated on the obs output
  type that serves it being registered), and the **effective video colorimetry**
  read back from `obs_get_video_info`. No hard-coded list behind any of them.

  This block declares a **presence, never a permission**. Not one filter
  property bound is emitted: which filter setting may be written, and between
  which values, stays owned by Prism's closed whitelist (ADR 023 §3.3, under its
  own security clearance) — deriving a bound from this inventory would void that
  control. Likewise the destination kinds are informative only: ADR 010's
  discriminated union and strict dispatch are untouched, and a kind the consumer
  does not know stays ignorable.

  Colorimetry is `read-only`, **not** `boot-fixed`: colourspace, range and pixel
  format are pinned at `obs_reset_video` and no request *and no env var* selects
  another one, so no list of "available" spaces is published — announcing a
  choice the binary cannot honour is exactly the decree this manifest exists to
  end. An enumeration that yields nothing publishes no entry at all, so the
  consumer keeps its own static list instead of reading an empty array as "none".

  The presence-only rule is locked on **both** sides: the client decoder
  surfaces nothing but `value`, and `scripts/probe-manifest-inventories.py`
  (wired into the offline probe suite) asks a live `pulsar.exe` what it really
  puts on the wire — every inventory item must carry exactly `value`, the
  `filters` entry nothing beside `applicability`/`values`, and
  `video_colorimetry` no selectable list.

- **The capability manifest declares the audio block** (#143, ADR Prism 027 §3.3
  bloc 2). Four new entries — `audio_monitoring`, `audio_tracks`,
  `audio_sample_rate`, `audio_speaker_layout` — each with its own regime.

  The one that matters is the first. Prism offers three headphone-monitoring
  keys as `applyClass: live`, "verified by read-back" of a state nobody ever
  established comes back — and indeed it does not: **nothing in Pulsar calls
  `obs_set_audio_monitoring_device()`**, so no device is ever bound and there is
  no write path at all. The manifest now says so out loud: `available` and
  `device_bound` are **always** emitted, `true` or `false`, and the regime is
  `read-only`, not `live`. A "no" you can read beats a silence you have to guess
  at. The device id/name appear only when a device is genuinely bound — libobs
  seeds its own `"Default"` / `"default"` placeholder in `obs_init_audio()` and
  Pulsar refuses to republish that seed as a binding.

  Tracks, sample rate and speaker layout are **read** from libobs
  (`MAX_AUDIO_MIXES`, the streaming output's mixer slots, `obs_get_audio_info()`),
  never written as constants — a `SPEAKERS_UNKNOWN` layout is declared absent
  rather than published as `"unknown"`, and the bound-track count is omitted
  off-air. `@clodocapeo/pulsar-client` exposes the block as `capabilities.audio`
  and, per the §3.2 rule, keeps a *missing* block absent instead of decoding it
  into a "no".

- **`GetCapabilities` becomes a versioned capability manifest** (#141, ADR Prism
  027 §3.1/§3.2 — P1 socle). The response now carries a `version` and a
  `capabilities` map in which **every entry declares its application regime**
  (`live` / `boot-fixed` / `read-only`) next to its values. That second field is
  the point of the change: Prism *derives* its apply-class from what Pulsar says
  instead of decreeing one, which is what made a preset silently unsettable and
  a replay bound silently wrong.

  The two hard-coded bounds are gone. The video bitrate window and the audio
  bitrate ladder are **read from the active encoder's libobs properties**
  (`obs_encoder_properties` off the streaming output, or
  `obs_get_encoder_properties` on the registered id when off-air), then narrowed
  by Pulsar's own setter policy — so the manifest can only ever announce
  something `SetVideoSettings` would accept. It may narrow, never widen.

  A window libobs does not expose is **declared absent**: the key is omitted, it
  is not replaced by a plausible constant. Absence is a positive answer and a
  consumer reads it as "keep your own static bound".

  Backward compatible in both directions: the pre-#141 top-level keys are still
  emitted verbatim, a client that ignores `capabilities` keeps working, and
  `@clodocapeo/pulsar-client` tolerates entries and regime strings it has never
  heard of. The encoder / audio / inventory / video blocks of ADR 027 §3.3 land
  separately (#142/#143/#144) — this change is their scaffolding, not them.

- **The v5 capability contract is a blocking CI gate** (#121, ADR Prism 026
  §3.3 palier 3). `scripts/probe-capability-contract.py` — until now an
  instrument you ran by hand (#116) — is wired into `scripts/run-probes.ps1`
  (Phase 1h), so `ctest` and the `offline probe suite (CTest)` job now fail on
  any v5 request that answers `result: true` without the effect it promises.
  No `continue-on-error`. It asks a question no other probe asks: not "does
  this feature work" but "does this request tell the truth". An **explicit
  refusal passes** — refusing honestly is correct behaviour; only a success
  that did not happen fails.

  The order matters and is visible in the history: the gate went in *after*
  #117, #119, #120 and #127 turned it green on its perimeter. Wiring it first
  would have made it red on day one, then ignored, then removed.

  The gate is **by tiers**, not all-or-nothing. **33 request types across 13
  families** (General, Scenes, Inputs, SceneItems, Filters, Transitions,
  Stream, Record, ReplayBuffer, VirtualCam, Outputs, StudioMode, Canvases) —
  54 of the 137 advertised types once the independent re-queries are counted,
  up from the 15 of the first pass. The list is frozen in the versioned
  artefact `scripts/contracts/capability-coverage.json` and cross-checked in
  both directions on every run: a subject that stops being driven fails the
  probe, and a subject driven but not declared fails it too. Widening it is a
  separate job; narrowing it is a diff a human has to approve. Families
  outside the list are measured ignorance, not failures.

  The pass turned up three defects it deliberately did **not** gate onto
  (wiring a gate onto a known red is what ADR Prism 026 §3.3 forbids); they
  were routed out as issues rather than silenced, and all three are fixed
  below (#129, #130, #131). The gate closed over them in the same release:
  `RemoveInput` is now a gated subject, `PauseRecord`'s two refusal
  preconditions are driven for real, and `StartStream` is judged on the
  `StreamStateChanged` event it puts on the wire.

- `pulsar-frontend-stub`: the **replay buffer is wired** (#117, ADR Prism 024
  §3.1). `replayOutput` was created at boot but nothing was attached to it —
  no encoders, no settings — so `obs_output_start` declined, and
  `GetLastReplayBufferReplay` returned an empty string forever. It now:
  - **borrows** the very same video + audio encoders already bound to the
    record and stream outputs (encode-once / fan-out, the pattern
    `pulsar-multi-stream::ensure_output` already runs). Arming the buffer
    adds **no** encoder to the process — the replay MP4 comes out at the
    same 6 000 kbps h264 as the recording written beside it;
  - carries real settings: `directory` = `recordDir`, filename template
    `pulsar-replay-%CCYY%MM%DD-%hh%mm%ss.mp4`, `max_time_sec`
    (`PULSAR_REPLAY_MAX_TIME_SEC`, 10..300, default 30) and `max_size_mb`
    (`PULSAR_REPLAY_MAX_SIZE_MB`, 16..8192, default 512);
  - fills `lastReplay` from the output's `get_last_replay` proc handler on
    the `saved` signal, so `GetLastReplayBufferReplay` returns a real path;
  - **refuses an off-air arm, loudly**. The buffer lives off the shared
    encoders; arming it while they are idle would spin one up for a
    partial, invisible pipeline. No replay off-air — an explicit no-go, not
    an oversight.

  The six v5 baseline requests were already compiled — no new `pulsar:*`
  request. `scripts/probe-replay.py` (offline suite, Phase 1d-bis) proves
  the whole round-trip: refused off-air, active on-air, a readable h264+aac
  MP4 on disk at the path the server reports.

### 🐛 Fixed

- `pulsar-frontend-stub`: **the v5 `StartStream` path is wired at last**
  (#131). `SetStreamServiceSettings` faithfully updated the stub's
  `streamService` — `GetStreamServiceSettings` read it back — but
  `obs_frontend_streaming_start()` never called `obs_output_set_service()`,
  and `obs_output_start()` refuses a service-flagged `rtmp_output` on its
  very first line when `output->service` is `NULL`. The v5 single-stream
  path was therefore **structurally unreachable**: no sequence of requests
  could make it work. The encoders had been attached all along; the whole
  defect was one missing binding. This applies the doctrine the fork already
  ratified in Phase 7 ("Approach A": the v5 `StartStream` / `StartRecord`
  path keeps working for Stream Deck / Companion / Streamer.bot, and
  multi-destination is purely additive) instead of revoking it.

  Same commit, the honesty corollary: `OBS_FRONTEND_EVENT_STREAMING_STARTING`
  was emitted **before** `obs_output_start()`, unconditionally, so a refused
  start still put a `StreamStateChanged: OBS_WEBSOCKET_OUTPUT_STARTING` on
  the wire — a #120-class lie, on the event channel instead of the response.
  It now follows a start libobs really took. That ordering is what makes the
  CI gate deterministic without a network: an rtmp output whose connect
  thread is still in flight legitimately reads `outputActive: false`, so the
  `STARTING` event — impossible to produce without the service binding — is
  the evidence the contract probe requires.

  `DescribeOutputRefusal` gained the matching cause: an output that *has* a
  service which cannot be connected to (`rtmp_common` with no stream key,
  say) is now named as such instead of falling back to the generic "the
  output is not configured".

- `pulsar-frontend-stub`: **`RemoveInput` actually removes the input and its
  scene items** (#129) — the same defect family as #119, on a different
  loop. `obs_source_remove()` only flags the source and fires the global
  `source_remove` signal; the scene items holding the last references are
  dropped by `obs_scene_prune_sources()`, which libobs calls **only** from
  `scene_video_render` — that is, only for a scene it is actually rendering.
  obs-studio closes that loop in its frontend; Pulsar's frontend stub did
  not, so `RemoveInput` answered `result: true` and the input stayed in
  `GetInputList` with its item in `GetSceneItemList` indefinitely (any scene
  that is not the program scene, forever). The stub now connects
  `source_remove` in `setup()`, disconnects it in `teardown()`, and prunes
  every scene in **two phases** — collect the scene refs during
  `obs_enum_scenes`, prune once the enumeration has returned — so the source
  list mutex and the scene video lock are never nested.

- `pulsar-websocket`: **`PauseRecord` / `ToggleRecordPause` refuse instead of
  wedging the muxer** (#130). Two guards, both previously absent:
  - pausing an output that is **not recording** answered `Success()`.
    `obs_output_pause()` returns false there and
    `obs_frontend_recording_pause()` is `void`, so the refusal was thrown
    away — the #120 lie, on a request #120 did not cover. Now
    `OutputNotRunning` (501).
  - pausing **before the muxer wrote its first byte** (`outputBytes == 0`)
    wedged `ffmpeg_muxer` permanently: `SaveReplayBuffer` then produced
    nothing and `StopRecord` / `StopReplayBuffer` answered `Success()` while
    `outputActive` stayed true. The root cause is upstream — libobs computes
    the pause window from `pause->last_video_ts`, which is still `0` until
    the first encoded frame, so the resume condition (an exact timestamp
    match) is never met. Patching libobs for an exotic trigger is outside
    this fork's mandate, so the websocket layer — the only layer that can
    *name* a cause — refuses the precondition with
    `InvalidResourceState` (604) and a comment saying exactly that.
    `outputBytes > 0` is a conservative proxy: it can refuse a legitimate
    pause for the few tens of milliseconds after `StartRecord`, never the
    reverse, and the client lifts the condition itself with
    `GetRecordStatus`.

- `pulsar-websocket`: the four output families no longer report an effect
  they never observed (#120, ADR Prism 026 §3.2). `StartReplayBuffer`,
  `StartRecord`, `StartVirtualCam`, `StartStream` and their `Stop*` /
  `Toggle*` counterparts called a `void` `obs-frontend-api` entry point and
  returned `Success()` unconditionally; libobs declines silently on an
  unconfigured output, so a client was told "started" while the next
  `GetXStatus` reported `outputActive: false`. Each handler now re-reads the
  real state after the action and answers an explicit error —
  `OutputNotRunning` (501) for a start, `OutputRunning` (500) for a stop —
  carrying the cause read off the server: `obs_output_get_last_error()` when
  libobs recorded one, otherwise the structural state that made it refuse
  (no service bound on a service output, no encoder bound on an encoded
  one). **No signature change**: no new request, no new status enum, no new
  response field.
  The refusal is decided from the output's own `"starting"`/`"stopping"`
  signal, which libobs emits only when it actually took the action — so an
  asynchronous completion still in flight (an rtmp connect thread, an
  `ffmpeg_muxer` flush) is reported as success, not as a failure, and no
  request ever waits for activation. The residual state poll is bounded by
  `PULSAR_OUTPUT_VERIFY_MS` (250 ms default) and is not reached on the
  nominal path. `scripts/probe-output-effect.py` drives a real refusal in
  each family plus a positive control and a latency bound.
  Integration of #117 with #120: the off-air replay refusal is Pulsar's own
  policy, taken *before* `obs_output_start`, so libobs recorded no cause and
  the verification could only answer the generic "the output is not
  configured" — false, since the encoders *are* attached, just idle. The stub
  now publishes the cause through `obs_output_set_last_error()` at the point
  of refusal, so #120 names it like any libobs cause. Nothing has to clear
  it: `obs_output_actual_start()` wipes `last_error_message` on the next real
  start.
- `pulsar-websocket`: the **by-name generic outputs** carry the same
  verification (follow-up to #120, same defect class, left out of scope
  there). `StartOutput`, `StopOutput` and `ToggleOutput` called
  `obs_output_start` / `obs_output_stop` and returned `Success()`
  unconditionally — reachable on every output the stub creates
  (`PulsarStream`, `PulsarRecord`, `PulsarReplay`, `PulsarVCam`) and on every
  `pulsar-multi-stream` destination. They now reuse
  `Utils::Obs::OutputHelper` (the #120 helper, not a second mechanism) and
  answer the same way; the refusal `comment` additionally **names the
  output** — ``The output `PulsarStream` did not start: no streaming service
  is configured …``. `ToggleOutput`'s `outputActive` response field is now
  the state read back from libobs, not `!wasActive`.
  `GetOutputStatus.outputReconnecting` was audited under the same rule and
  left unchanged: it is a straight read of libobs' reconnect atomic
  (`os_atomic_load_bool(&output->reconnecting)`), with no server-side mirror
  that could drift. What it inherits and is now documented is the libobs
  pairing — `obs_output_active` is `active || reconnecting`, so a
  reconnecting output reports both flags true.
  `scripts/probe-output-effect.py` gains cases F (real refusal on
  `PulsarStream`, no service bound), G (positive control: a legitimate
  generic stop of a live `PulsarRecord` still succeeds and the effect is
  real on both views) and H (the `outputReconnecting` invariants, asserted
  on every `GetOutputStatus` it issues).

### 🔒 Security

- **The obs-websocket server binds the loopback, not every interface**
  (#134, Bastion on the PR #133 revalidation). `WebSocketServer::Start`
  called `listen(port)` (the v6 any-address, dual-stack) or
  `listen(tcp::v4(), port)` (`0.0.0.0`) — upstream's default for a desktop
  app the user opts into exposing. In Pulsar it meant the entire v5
  surface, **including the stream-egress path `#131` had just made live**,
  was reachable from the LAN behind nothing but the session password —
  a password the CI failure-log artefact carries in clear
  (`pipeline.yml`, 7-day retention). Nothing needed that reach: every
  consumer connects to `127.0.0.1` (`packages/pulsar-bundle*/src/spawn.ts`,
  the `PULSAR_READY` sentinel, every `scripts/probe-*.py`), and
  `docs/PROTOCOL.md` already **claimed** loopback-only — the code now
  makes that claim true rather than the doc describe a wish.

  The address is a single config field (`Config::BindAddress`, default
  `127.0.0.1`), widened only by an explicit `PULSAR_WS_BIND`, which logs a
  warning when it is not a loopback address. Env-only, deliberately: it is
  the parent process that decides how far the server reaches, and keeping
  it out of the persisted `config.json` means a stale or tampered config
  cannot silently widen the bind on a later boot. `--websocket_ipv4_only`
  is subsumed (the address decides the family) and says so when it
  contradicts an explicit override.

- **The v5 egress refusal covers every `rtmp_common` service, not just
  Twitch** (#135, Bastion on the PR #133 revalidation). The rule the guard
  states is "this path never resolves an ingest URL out of a downloaded
  list we do not control" — but its predicate matched the literal service
  name `Twitch`, so YouTube, Kick, Trovo and the hundreds of other
  `rtmp_common` entries went through the very same `update_ingest`
  resolution, out of the very same list, several of them with cleartext
  `rtmp://` servers. The dangerous mechanism is the resolution, not the
  platform. `IsTwitchCommonService(type, settings)` becomes
  `IsRtmpCommonService(type)`: the **type alone** decides, at both seams,
  and the refusal message names the mechanism instead of one platform.
  No capability is lost — `rtmp_custom` with an explicit server already
  covers the legitimate operator need, in the clear, which is the residual
  ADR 010 §5 accepts.

- **The boot placeholder is neutral** (#136). The stub created its
  placeholder streaming service as `rtmp_common` / "Twitch", so the safety
  of the state Pulsar boots in — before any operator configuration — rested
  on the egress gate **refusing** it. Correct, but by rebuttal. It is now
  an empty `rtmp_custom`: it names no platform, resolves nothing out of any
  list, and simply has no destination to connect to. The default path is
  safe by construction, with nothing to refuse; the gate still holds for
  whatever a v5 client pushes afterwards, but is no longer what makes the
  default safe.

- **The v5 stream path can no longer send to Twitch in cleartext** — the
  regression `#131` would otherwise have introduced against `#114` /
  `1.2.2` (Bastion C1 on PR #133, form **(b)**). Binding `streamService` to
  `streamOutput` (above) is what made the v5
  `SetStreamServiceSettings` + `StartStream` path a **live egress** for the
  first time; `#114` had closed the cleartext hole partly by leaving that
  path dead. An `rtmp_common` service named `Twitch` resolves its ingest
  through upstream's `update_ingest`
  (`upstream/plugins/rtmp-services/rtmp-common.c`), which falls back to the
  bundled default `rtmp://live.twitch.tv/app`
  (`service-specific/twitch.c:45`) whenever the downloaded ingest list is
  absent — first run, cold cache, offline. A v5 client pushing a Twitch
  service plus a key and calling `StartStream` would have put that key on
  the wire unencrypted, on a path whose twin `pulsar:StartDestination`
  guarantees `rtmps://` by `static_assert`. Worse, the stub's own **boot
  placeholder** is exactly that service, so no request was even needed to
  arm the gun.

  **Twitch is now barred from the v5 single-stream path**, at both seams:
  `SetStreamServiceSettings` refuses `rtmp_common` + `service: "Twitch"`
  with `InvalidRequestField` (400), and `obs_frontend_streaming_start()`
  refuses to bind such a service at all — including the boot placeholder —
  so the refusal holds whatever the caller did upstream of it. Twitch
  egress goes through `pulsar:StartDestination`, which already carries the
  compile-time `rtmps://` guarantee. The v5 path stays alive for
  `rtmp_custom`, which is the Stream Deck / Companion compatibility `#131`
  exists for. *(#135, above, has since widened this refusal from Twitch to
  the whole `rtmp_common` type — the entry is kept as the record of how the
  rule was first drawn.)*

  Two other forms were considered and rejected. *(a)* refusing any resolved
  `rtmp://` URL would break parity with the twin, which deliberately
  accepts `rtmp://` for operator-supplied endpoints (a LAN relay), or force
  two divergent scheme policies onto one product. *(c)* patching
  `twitch.c:45` in the vendored submodule would bury a Pulsar security
  invariant inside upstream code — re-litigated at every submodule bump,
  invisible to anyone reading Pulsar's own sources. Form (b) keeps one
  rule, "Twitch egress is the multi-stream plugin's job", enforced where
  the egress is decided.

- **`SetStreamServiceSettings` validates its destination like
  `pulsar:StartDestination` does** (Bastion C2 on PR #133). The v5 request
  applied no schema at all: any service type, any settings. Its twin
  front-loads `is_rtmp_scheme()` + non-empty-key validation before any
  `obs_output_*` allocation (`pulsar-multi-stream/src/plugin-main.cpp:100-121`).
  A newly live egress path must not be more permissive than its twin, so
  the same two rules now apply: the resolved server must be `rtmp://` or
  `rtmps://` and the stream key must be non-empty, else the request answers
  `InvalidRequestField` (400) naming the cause and **applies nothing**
  (validated on a throwaway private service, so a refusal cannot half-write
  the frontend's). Same-type calls still merge onto the current settings —
  and it is the **merged** result that is validated, so a partial update
  cannot inherit its way past the rules.

  The predicate lives in one header-only file,
  `plugins/pulsar-frontend-stub/include/pulsar-stream-egress.h`, shared
  verbatim by the configuration seam (`pulsar-websocket`) and the start seam
  (`pulsar-frontend-stub`): two link units, one rule, no drift.

### ✅ Tested

- `scripts/probe-loopback-bind.py` — the executable form of #134, at the
  **socket** layer (no v5 request: the property is about who can open the
  socket at all). Wired into the offline suite (Phase 1f-ter). Three legs:
  the loopback still accepts and still completes a v5 `Identify` (a bind
  fix that broke *that* would be worse than the exposure); a TCP connect to
  this host's own non-loopback address, on the same port, must **fail** —
  it succeeds on the pre-fix binary; and `PULSAR_WS_BIND=0.0.0.0` does
  re-open it, so the loopback default is a decision and not an accident.
  The probe never touches the network (it asks the routing table which
  local address would be used, via a UDP `connect()` to TEST-NET-1 that
  sends no packet) and degrades to exit 3 (typed skip) on a host with no
  routable address, where the boundary is unobservable.

- `scripts/probe-stream-egress-guard.py` — the executable form of both
  guards above, wired into the offline suite as a **blocking** gate
  (Phase 1f-bis, no skip path, no `continue-on-error`: a security invariant
  with a tolerated red is not an invariant). Widened with #135/#136: the
  **boot placeholder** leg now requires a *neutral* placeholder (not
  `rtmp_common`, no server, no key) and a `StartStream` refused for want of
  a destination rather than by rebuttal, and the configuration leg drives
  four more `rtmp_common` payloads — `YouTube - RTMPS`, `Kick`, `Trovo`
  with a cleartext server, and one with **no** `service` setting at all —
  each of which the #133 binary accepted. Both changes are red on that
  binary and green here. The original cases stand: the Twitch
  configuration refusal in both spellings (`Twitch`, `twitch`) and its
  atomicity (the refused key must not be written anyway); a non-`rtmp`
  scheme; an
  empty key; the **merge** path (pushing only `server` onto a service whose
  key is still empty must stay refused); and the non-regression leg —
  `#131`'s own nominal `rtmp_custom` destination still configures **and**
  still reaches `StreamStateChanged: OBS_WEBSOCKET_OUTPUT_STARTING`, so the
  guard did not re-kill the path it protects. Every refusal must carry a
  **named** cause; a bare code would be the `#120` defect wearing a security
  hat. No network: the nominal destination is a deliberately unreachable
  `rtmp://127.0.0.1:1`.

- `scripts/probe-vcam-scene-mode.py` — **#119 resolution criterion 3**
  (virtual cam source mode, `VCAM_SCENE`) was reasoned about but never
  exercised. The probe creates `ZabVirtualCamSource` over the **wire**,
  asserts `GetSceneList` now lists it (the scene mirror used to hide exactly
  that), puts a *different* scene on program so a silent fallback to the
  program mix would show, then starts the cam and demands both the real
  effect (`GetVirtualCamStatus.outputActive`) and the stub's own
  `virtual cam SOURCE mode -> 'ZabVirtualCamSource'` log line. Wired into
  the offline suite (Phase 1g). The criterion is split along what each
  machine can actually answer: the **scene resolve** — the only half the
  mirror removal could have broken, and it runs before the device is
  touched — is asserted everywhere, including on a CI runner; the **device**
  leg needs a real virtual-camera DirectShow filter (libobs gates the whole
  `virtualcam_output` type on it, `win-dshow/dshow-plugin.cpp:48`) and
  degrades to exit 3 (typed skip) with what to install printed out, rather
  than passing silently. Exercised end to end, device included, on a
  workstation that has the OBS virtual camera installed.
- both probes now force `errors="replace"` on their own stdout/stderr: on a
  non-English Windows the libobs log lines they quote are cp1252-hostile,
  and a failure used to surface as an `UnicodeEncodeError` traceback that
  hid the assertion which actually fired.

## [1.2.2] - 2026-07-26

### 🔒 Security

- `pulsar-multi-stream`: the `twitch` destination kind no longer puts the
  Twitch stream key on the wire in cleartext (#113, PR #114). The pinned
  ingest URL moves from `rtmp://live.twitch.tv/app/` to
  `rtmps://ingest.global-contribute.live-video.net/app/` — the
  `url_template_secure` of the `Default` entry of
  <https://ingest.twitch.tv/ingests>. The stream key is a bearer
  credential and travels inside the RTMP connect handshake, so every
  go-live previously exposed it to anyone on the path; the legacy
  `live.twitch.tv` host is not in the published ingest list and refuses
  TLS on :1935, so switching the scheme alone was not an option.
  mbedTLS/librtmp already carry the TLS path (`obs-outputs` built with
  `USE_MBEDTLS`) and librtmp derives the transport from the scheme — no
  extra service setting. There is no cleartext downgrade: a failed
  handshake or a failed certificate verification aborts in
  `RTMP_Connect1`. A `static_assert` pins the scheme at compile time and
  `scripts/probe-twitch-rtmps.py` guards it (real ingest passes the TLS
  stage; two negative controls prove a TLS failure is loud and fatal).
  Refs ADR 021 (Prism) palier 1.

  **Consumers must upgrade** — the fix lives in the compiled plugin, so
  a Prism/embedder still on `1.2.1` keeps streaming in cleartext even
  with this source merged. Bump to `@clodocapeo/pulsar-bundle-full`
  `1.2.2` (postinstall pulls `pulsar-windows-x64-full-v1.2.2.zip`).

## [1.2.1] - 2026-07-05

### 🐛 Fixed

- `pulsar-scene-source`: repeated `pulsar-scene:SetCaptureSource` calls no
  longer strand stale `browser_source` items on the program scene (#110). The
  new source was created (canonical name `PulsarSceneSource`) before the old
  one was removed, so libobs de-duped the fresh instance to
  `PulsarSceneSource 2`; the exact-`strcmp` cleanup then missed every numbered
  variant, leaving them accreting on the scene indefinitely and letting a
  name-based consumer (Prism's `findBrowserSourceName`) lock onto a stale
  instance from the 3rd re-point on. The cleanup now runs before the fresh
  source is added; the outgoing managed source is renamed out of the
  canonical name **synchronously** (`obs_source_set_name` updates libobs's
  global name table under lock, whereas scene-item removal only *schedules*
  the source's deferred destruction — relying on that release was an
  intermittent race), so the fresh source can then reliably reclaim the
  canonical name; and the managed-item matcher recognises libobs de-dup
  variants (`base <n>`) so any pre-existing drift is swept too.
  Regression-guarded by `scripts/probe-scene-name-drift.py` (24 rapid
  re-points) in the offline probe suite.

## [1.2.0] - 2026-07-03

### ✨ Added

- `pulsar-frontend-stub`: boot-time GPU video-encoder selection (ADR 004
  §3.1-3.2). New env vars `PULSAR_VIDEO_ENCODER` (`x264`/`nvenc`/`qsv`/`amf`/
  `auto`), `PULSAR_VIDEO_PRESET`, `PULSAR_VIDEO_PROFILE`,
  `PULSAR_VIDEO_RATE_CONTROL`, `PULSAR_VIDEO_KEYINT_SEC`, all resolved against
  the live `obs_enum_encoder_types()` set (H.264 only) with a mandatory typed
  fallback to `obs_x264` — an absent family, a null `create()`, or an invalid
  knob degrade silently (logged) to today's byte-identical x264 path; the spawn
  never fails on encoder choice. Encoder identity is boot-fixed (no live swap),
  same tier as `PULSAR_FPS`/`PULSAR_RESOLUTION`.
- `pulsar-multi-stream`: new `pulsar:GetCapabilities` vendor request (ADR 004
  §3.3) — enumerates the encoder families this build exposes (mapped from
  `obs_enum_encoder_types()` to the whitelisted short names `x264`/`nvenc`/
  `qsv`/`amf`, never a raw obs id) plus `active_encoder`, the `video_bitrate`
  `{min,max}` window and the `audio_bitrate` ladder. `GetVideoSettings` gains
  `video_encoder`/`video_preset`/`video_profile` for a complete off-air
  snapshot; `SetVideoSettings` now rejects those three fields with the same
  typed boot-fixed error as `fps` (no live encoder swap — ADR 004 §3.4).
- `@clodocapeo/pulsar-client`: `pulsar.capabilities` namespace
  (`client.capabilities.get()` → typed `PulsarCapabilities`) wrapping
  `pulsar:GetCapabilities`; `VideoSettings` gains `videoEncoder`/`videoPreset`/
  `videoProfile`.
- `@clodocapeo/pulsar-client`: `pulsar.audio` namespace — stream-level mic
  control (mute/unmute/toggle, device enumeration + selection via
  `SetInputSettings.device_id`) wrapping the native obs-websocket v5 `Input*`
  requests, no vendor plugin involved. Mute state lives on the mic input
  itself, not on any scene, so cockpit mic controls survive scene switches.
  Adds the typed `inputMuteStateChanged` event.

## [1.1.0] - 2026-06-10

Operability + M10 transition groundwork release. Builds on the V1 headless
broadcast engine with: a governance/merge-gate CI surface, a frozen
cross-service `scene_control` contract (Blue → Orion leaf → Solar/Prism),
the M10 "blue-driven scene transition" harness and probes, and a dormant
native-stinger compositing capability gated OFF by default. No change to the
public spawn/handshake (PRISM-EMBEDDING) or the obs-websocket request surface
— all additions are backward-compatible (minor bump per `docs/PROTOCOL.md`).

### ✨ Added

- **CI compliance workflow (`compliance.yml`).** Org merge-gate conformance,
  kept separate from the build pipeline: `secret-scan` (trufflehog verified
  history+filesystem scan **+** detect-secrets audit against
  `.secrets.baseline`), `deps-audit` (npm `--omit=dev --audit-level=high`,
  high/critical CVE blocks), `lockfile-check` (`npm ci --dry-run`, no drift,
  stray-`yarn.lock` guard) and `codeowners-check` (structural CODEOWNERS
  validation). No error-suppression toggles — every job can turn a PR red.
- **`scene_control` cross-service contract** (`scripts/contracts/scene_control/`).
  Single source of truth for the leaf that travels Blue → `Orion leaf` →
  Solar/Prism/probe, with a schema validator, valid/malicious fixtures and a
  contract test (`test_scene_control_contract.py`) bound to a mirror of Blue's
  leaf_mapper. Wired into CI as the `contract tests (scene_control)` job.
- **M10 transition harness** (`scripts/m10_setup.py`, `run-m10.ps1`,
  `run-m10-live.ps1`, `m10_orion_standin.py`) creating the two
  `monitor_capture` scenes and the Solar/CEF overlay used for the
  blue-driven scene transition, plus the loopback Orion-WS stand-in.
- **Native stinger compositing**, gated behind the `PULSAR_NATIVE_STINGER`
  env flag (**default OFF / dormant**). Adds a fade + stinger transition pair
  bound as the encoder output source, with `PULSAR_STINGER_ASSET` to pin a
  **local-only** demo asset path. The flag is resolved once at boot from the
  process environment and is **never** reachable from a leaf / obs-websocket /
  network value (Bastion invariant, ADR 003 §A4.5).
- **OBS version tagging** — `OBS_VERSION` is suffixed with a `pulsar` marker
  so a built binary is identifiable as the fork (`patches/0001-…`).
- **ATL-dependent plugin build gate** behind `PULSAR_HAVE_ATL`
  (`patches/0002-…`), with a runbook for the missing-build failure mode.
- **New probe suite** — 30 s Twitch scene-switch probe, M1/M2/M3/M6 milestone
  probes (binary smoke, media-output→MP4, CEF browser-source capture, real
  Solar scene on air), the M10 Canvas-live probe, the GPU-coexistence spike
  (`monitor_capture` + CEF `browser_source` on GPU) and a flag-aware stinger
  smoke probe.
- **Pinned stinger demo asset** generator (`scripts/assets/`,
  `generate-stinger-demo.ps1` + manifest) for the dormant native path.

### ♻️ Changed

- **Pivot to a Solar/CEF overlay transition (M10).** The transition is no
  longer an OBS-native media transition: Solar/CEF animates a full-screen
  opaque overlay over the two captures and the underlying screen change is an
  instantaneous hard-cut hidden under the overlay plateau. The leaf
  co-specifies the overlay animation (Solar) and the `cut_at_ms` (Prism); the
  OBS-native form (media `asset_id` / `path` / action verbs) is superseded and
  kept only behind the dormant flag.
- **Harness capture method forced to WGC** (Windows Graphics Capture) to prove
  `monitor_capture` coexists with the CEF browser source headless; Orion scene
  default migrated to the overlay shape.
- **Transition output binding moved out of `setup()`** — the encoder output
  source is now driven by the transition (passthrough when idle, blend
  mid-switch) rather than a raw scene bind.
- **Docs refresh** — full `docs/` set re-synced (ARCHITECTURE, DEVELOPMENT,
  PROTOCOL, PRISM-EMBEDDING) and `CLAUDE.md` untracked (now local-only).

### 📝 Docs

- **ADR 001** — ATL build gate + CI compliance, accepted.
- **ADR 002** — M8 Canvas-authored live test, accepted.
- **ADR 003** — blue-driven OBS scene transition (M10), accepted, through
  Amendment 5 (Solar/CEF overlay pivot, Orion wipe-cover authoring link,
  M9-premise/transport corrections).
- **Runbook** — `docs/runbooks/atl-missing-build-failure.md`.
- Package READMEs expanded (`pulsar-client`, `pulsar-bundle`,
  `pulsar-bundle-full`, `pulsar-frontend-stub`).

### 🔧 CI / Build

- `pipeline.yml` gains the `contract tests (scene_control)` job (ubuntu,
  parallel to lint) plus offline M10 harness/probe tests.
- New `scripts/build-win.ps1` build entrypoint.
- `.gitignore` now excludes the local `/CLAUDE.md` agent constitution.

### ⚠️ Notes

- `PULSAR_NATIVE_STINGER` is **dormant** in this release: unset (the default)
  keeps OBS doing a raw hard cut, the stinger source is never registered and
  no media is decoded. It exists in `main` as a future capability only.
- The live M10 transition on-air leg (overlay actually compositing, leaf read
  off `/show/stream`) is proven by the CTest integration suite + an operator
  antenna run, not by the offline CI contract/probe tests.

## [1.0.0] - 2026-05-02

V1 — first stable release. Pulsar is now a production-grade headless
broadcast engine that Prism (and any future consumer) can bundle and
spawn confidently. The full set of changes squashed into the V1
readiness commits on `main`, summarised :

### Added

- **CEF browser_source via the pulsar-browser fork.** Forked obs-browser,
  dropped the `obs_browser_initialize` FFI surface, co-located the
  helper exe with `libcef.dll` so Windows resolves CEF imports
  without manual staging. browser_source now renders HTML/CSS/JS
  scenes into the encode pipeline, used by the live-broadcast probe.
- **Session credentials seeded at boot.** `PULSAR_PORT` and
  `PULSAR_PASSWORD` env vars override any persisted obs-websocket
  config before plugins load ; a `PULSAR_READY ws=… password=…`
  sentinel is emitted on stdout for the spawning process to parse.
  No more disk race against `obs-websocket/config.json`.
- **/SUBSYSTEM:WINDOWS pulsar.exe** with `AttachConsole(ATTACH_PARENT_PROCESS)`.
  Spawn from Prism / scripts no longer allocates a visible cmd.exe
  window ; direct invocation from a real terminal still prints to
  the operator's console.
- **`docs/PRISM-EMBEDDING.md`** consumer spawn / handshake / lifecycle
  contract (mandatory `cwd`, `windowsHide:true`, READY sentinel
  parse loop, shutdown protocol).
- **Live-broadcast proof on every release.** The pipeline pushes a
  10 min Twitch broadcast, records locally via `StartRecord`,
  re-encodes with ffmpeg CRF 23 (~5-25× smaller than source CBR),
  publishes the MP4 to GitHub Pages so the README `<video>` plays
  inline, and attaches the same MP4 to the GitHub Release.
- **Lag-attribution diagnostic JSON** (`diagnostic.json`). Per-poll
  perf samples (active_fps, render_ms, output_skipped, effective
  bitrate) + summary stats + ffprobe of the MP4. Uploaded as
  workflow artefact on every run.
- **Apple-keynote test scene.** Hand-coded `test-scene.html` shell
  + `prism-v2-app.jsx` React app. Six telemetry stats bound to
  `pulsar:GetAdaptiveState`, Web Audio sound design (event-only,
  no background music), `Introducing Pulsar` letter-cascade intro
  with the `Pulsar` word warming to SF System Orange.
- **CTest-driven offline probe suite**, wired into the pipeline as
  the `offline probe suite` job. Probes : websocket, source-kinds
  (input kind inventory smoke), events, adaptive, record.
- **Binary-export gate broadened** to every Pulsar plugin DLL, not
  just `pulsar.exe`. `pulsar.exe` + `pulsar-browser-page.exe` must
  export zero symbols ; plugin DLLs may export only the OBS module
  ABI (`obs_module_load`, `obs_module_set_pointer`, …).
- **`pulsar-multi-stream.samples` counter** — the adaptive worker
  exposes a monotonic sample count so external observers can
  confirm liveness without waiting for a bitrate adjustment.

### Changed

- **CI consolidated from 6 workflows into 1 `pipeline.yml`** with
  9 isolated jobs sharing a single `pulsar-rundir` artefact. No
  more parallel rebuilds doing the same work. `concurrency:
  pipeline-<ref>` with `cancel-in-progress: true` cancels in-flight
  runs on the same ref.
- Pipeline trigger matrix : push branch / PR = 60 s smoke ; push to
  `main` = 10 min release-grade broadcast + gh-pages publish ; push
  tag `v*.*.*` = + package + GitHub Release attach + npm publish ;
  workflow_dispatch = configurable.
- **WASAPI mic source is opt-in** via `PULSAR_MIC_DEVICE_ID`. Hosts
  without a default input device (CI runners, servers) no longer
  spam `Device '' invalidated. Retrying` every 2 s.
- `pulsar-multi-stream::release_destination_handles_locked` does a
  graceful stop + 500 ms drain tail before release. Avoids a
  use-after-free between `obs_output_release` and the worker
  thread on the rtmp_output ECONNREFUSED-fast path.

### Fixed

- CEF GPU subprocess `Reason: '63'` crash on launch — root cause
  was the helper exe living in `bin/64bit/` while libobs's plugin
  loader expected it in `obs-plugins/64bit/` next to `libcef.dll`.
- Black-screen broadcast on the 30-min main run when unpkg.com
  flaked. React + ReactDOM + Babel are now vendored under
  `scripts/live-test/vendor/`.
- The `pulsar-live-broadcast-proof.mp4` (stable name) was missing
  from the gh-pages upload due to a too-narrow glob ; the README
  inline player no longer 404s.
- pulsar-scene-source vendor namespace renamed (`pulsar` →
  `pulsar-scene`) to disambiguate from `pulsar-multi-stream`.

### Skipped (tracked as TODO upstream-obs)

- `probe-multi-stream.py` is excluded from the offline suite. The
  destination lifecycle has known race-condition crash paths in
  obs upstream (rtmp_output worker vs ECONNREFUSED, ffmpeg_muxer
  flush vs Stop, service-ref vs worker exit ordering). The
  `pulsar:CallVendorRequest` API contract is exercised by the
  live-broadcast probe against a real Twitch ingest. Tracked as
  TODOs in `run-probes.ps1`, the multi-stream plugin source, and
  the probe.
- The two specific sub-tests inside probe-multi-stream that
  exercise the racey paths (`StartDestination` on a dead RTMP
  address + `RemoveDestination` while active) are commented out
  with TODO(upstream-obs) markers for when the upstream fixes land.

## [0.2.1] - 2026-04-30

### Added

- `LICENSE` file shipped inside each npm package tarball — previously
  the `files[]` arrays referenced a `LICENSE` that did not exist on
  disk, so published tarballs had no licence text. Each package now
  ships its own copy.
- README "License" section expanded on all three packages to clarify
  what users actually receive on disk and how the GPL applies.

### Changed

- `@clodocapeo/pulsar-bundle` and `@clodocapeo/pulsar-bundle-full`
  `package.json` `license` field corrected from `MIT` to
  `GPL-2.0-or-later`. The bundles ship `pulsar.exe` (libobs + Pulsar
  plugins, GPL-2.0-or-later); declaring them MIT was misleading and
  hid the GPL §3 source-distribution obligation that flows to
  redistributors. The aggregate is GPL.
- `@clodocapeo/pulsar-client` stays MIT — it contains no libobs code,
  links nothing GPL, and speaks obs-websocket v5 over a WebSocket.
  The README now states this explicitly so consumers building
  proprietary tools on top of the protocol know the wrapper is safe
  to embed.

## [Unreleased - older entries]

### Added

- Initial repository scaffold: README, CLAUDE.md, top-level
  CMakeLists.txt skeleton, docs (architecture, protocol, development),
  patches/ + plugins/ + scripts/ placeholders, GitHub Actions workflow
  skeletons.
- LICENSE — GPL-2.0-or-later, verbatim text from gnu.org.
- `upstream/` git submodule wiring to `ZabLaboratory/obs-studio`
  (fork of `obsproject/obs-studio`), pinned to tag **32.1.2**
  (commit `fb4d98bf88fae5fc85cb11fc57f7c5e309282194`, released
  2026-04-21).
- Patch pipeline — `scripts/build-win.ps1` now resets `upstream/`
  to the recorded submodule SHA (read via `git submodule status
  --cached`) and applies every `patches/*.patch` via `git am` in
  lexical order before configure. Idempotent: each run starts from
  the pinned commit + N patches.
- `patches/0001-build-tag-OBS_VERSION-with-pulsar-suffix.patch` —
  appends a `-pulsar` suffix to the runtime `OBS_VERSION` string
  so any binary built from this fork is observable as such (window
  title, About dialog, log preamble). First demonstrator that the
  patch lifecycle works end-to-end. Validated runtime: window title
  reads `OBS 32.1.2-1-g<sha>-pulsar`.
- Headless build mode (Phase 3a). `scripts/build-win.ps1` defaults
  to disabling Qt frontend and the CEF browser source plugin via
  `-DENABLE_FRONTEND=OFF -DENABLE_UI=OFF -DENABLE_BROWSER=OFF`.
  No `obs64.exe`, no Qt6 DLLs in the rundir, libobs core + 25
  modules build. `User Interface` and `Browser sources are not
  enabled by default` listed under Disabled Features at configure
  time. Pass `-GuiBuild` to opt back in to the full obs-studio
  build for debugging or comparison.
- `-Clean` switch on `build-win.ps1` — wipes `upstream/build_x64`
  before configure so stale artefacts from a previous mode (e.g.
  obs64.exe + Qt6 DLLs left in rundir by a GUI build) do not
  contaminate a subsequent headless run. Dep caches under
  `upstream/.deps/` are preserved.
- **Phase 3b — first headless run.** New `pulsar.exe` executable
  built from `plugins/pulsar-headless/main.cpp` (37 KB), linked
  against the libobs that upstream produced. Phase 3b proof of
  life: the binary calls `obs_startup`, libobs initialises (CPU
  detection, default video canvas creation, etc.), prints
  `pulsar-headless: libobs 32.1.2-1-g<sha>-pulsar initialised`,
  then `obs_shutdown` cleans up. Exit code 0, no Qt loaded.
- **Phase 4a — long-running headless service.** `pulsar.exe`
  becomes a real service: configures default video (1080p30
  NV12 D3D11) via `obs_reset_video`, audio (48 kHz stereo) via
  `obs_reset_audio`, lets libobs's default module paths
  discover plugins, calls `obs_load_all_modules` +
  `obs_post_load_modules`. Wires `SetConsoleCtrlHandler` so
  Ctrl+C / window close / system shutdown flips an atomic
  `g_running` flag, then a 100 ms idle loop polls it. Graceful
  `obs_shutdown` on exit. ~66 MB RAM idling, vs 216 MB for the
  Qt obs64.exe. **20 plugins loaded exactly once** (not the
  duplicate registrations the first attempt produced).
- obs-deps runtime staging in `build-win.ps1`. Upstream's CMake
  copies FFmpeg / zlib DLLs to the rundir as part of the
  frontend build steps; with `ENABLE_FRONTEND=OFF` the copy
  never happens and `pulsar.exe` fails to load with
  `STATUS_DLL_NOT_FOUND` (0xC0000135) as soon as the loader
  resolves obs.dll's imports. The build script now stages every
  `*.dll` from `upstream/.deps/obs-deps-*/bin/` into
  `rundir/bin/64bit/` after the Pulsar plugin build.
- **`obs_add_module_path` removed from `pulsar-headless`.** libobs's
  built-in `add_default_module_paths()` (in
  `upstream/libobs/obs-windows.c:43`) already registers
  `../../obs-plugins/64bit/` and `../../data/obs-plugins/%module%/`
  on Windows. Calling `obs_add_module_path` ourselves with the
  same paths was duplicating every module load.
- **Phase 4b — Qt infrastructure for libobs Qt-linked plugins.**
  `pulsar-headless` now constructs a `QApplication` early in `main`
  with `QT_QPA_PLATFORM=minimal`, so libobs plugins that link
  against Qt6 (notably the upstream obs-websocket) can be loaded
  without crashing on `QObject` machinery. The build script stages
  the Qt6 runtime (`Qt6Core`, `Qt6Gui`, `Qt6Widgets`,
  `Qt6Network`, `Qt6Svg`, `Qt6Xml`) plus the `qminimal` /
  `qwindows` platform plugins from the `obs-deps-qt6-*-x64`
  tarball into the rundir. RAM cost: ~5 MB (66 MB → 71 MB idle).
- **Upstream obs-websocket disabled.** Pass
  `-DENABLE_WEBSOCKET=OFF` to upstream's CMake. The upstream plugin
  hardcodes Qt UI dependencies (`forms/SettingsDialog`,
  `forms/ConnectInfo`) and calls `obs_frontend_get_current_profile_path`
  in its `obs_module_load` migration path, which crashes under our
  headless service because no frontend has registered. Phase 4c
  introduces a `plugins/pulsar-websocket/` vendor fork with Qt UI
  and frontend-api migration calls stripped.
- **Phase 4c — pulsar-websocket vendor fork (source).** The
  obs-websocket plugin source tree (v5.7.3) is vendored under
  `plugins/pulsar-websocket/` with three intentional differences
  from upstream:
  1. `src/forms/` removed entirely (no Qt SettingsDialog /
     ConnectInfo / images / resources.qrc).
  2. `src/obs-websocket.cpp`'s `obs_module_load` no longer
     constructs `SettingsDialog` and no longer registers a Tools
     menu entry. The `forms/SettingsDialog.h` include and the
     `_settingsDialog` global are gone.
  3. `src/Config.cpp`'s `MigrateGlobalConfigData()` and
     `MigratePersistentData()` are reduced to no-ops. Pulsar starts
     from a clean state -- there are no legacy obs-studio
     obs-websocket configs to migrate, so the calls into
     `obs_frontend_get_app_config()` and
     `obs_frontend_get_current_profile_path()` (which return null
     under headless and crash the migrate path) are not made.

  The CMakeLists.txt is a stub that aborts with `FATAL_ERROR` if
  `PULSAR_BUILD_WEBSOCKET=ON` is set. Phase 4d adds the actual
  build wiring (sources, deps from `upstream/.deps/`,
  Qt6::Core + Qt6::Network link, `obs.lib` link, output target).
- **Phase 4d -- pulsar-websocket builds + listens.** The plugin
  CMakeLists is now a real build target. Output:
  `obs-websocket.dll` (2.8 MB) dropped into
  `rundir/obs-plugins/64bit/`, en-US locale staged into
  `rundir/data/obs-plugins/obs-websocket/locale/`. Linkage:
  `obs.lib` + `obs-frontend-api.lib` from
  `upstream/build_x64/`, `Qt6::Core` + `Qt6::Gui` +
  `Qt6::Widgets` + `Qt6::Network` from the obs-deps Qt6 tarball,
  `nlohmann_json::nlohmann_json` from obs-deps. Header-only Asio
  + websocketpp resolved via include path on the
  `obs-deps-*-x64/include/` directory.

  Two extra patches were needed beyond the Phase 4c source changes
  to make it actually load + listen under headless:

  - **`src/Config.h` -- `ServerEnabled` defaults to `true` (was
    `false` upstream).** Upstream relied on `SettingsDialog`
    consenting to start the server. With the dialog removed, the
    server is the entire reason the plugin exists, so it must be
    enabled out of the box.
  - **`src/obs-websocket.cpp` -- include `forms/SettingsDialog.h`
    and the `_settingsDialog` global removed, alongside the
    `obs_frontend_*` Tools-menu wiring inside `obs_module_load`.**
    These were applied in Phase 4c but documenting them here too
    since they are part of the runtime story.

  Also: `Qt6::Widgets` and `Qt6::Gui` had to come back into the
  link list (Phase 4b's plan was Core+Network only) -- the source
  pulls in `QSystemTrayIcon`, `QImageWriter`, `QGuiApplication`,
  `QMainWindow`, etc. across `utils/Platform.h`,
  `requesthandler/RequestHandler_Config.cpp`,
  `requesthandler/RequestHandler_General.cpp`,
  `requesthandler/RequestHandler_Sources.cpp`,
  `requesthandler/RequestHandler_Ui.cpp`. The widgets are never
  instantiated at runtime in headless mode (no menu, no UI
  request paths exercised) but the headers must compile and the
  symbols must link.

  Validated end-to-end: `pulsar.exe` starts, `obs-websocket.dll`
  loads, `[Config::Load] Existing configuration not found, using
  defaults.`, `(FirstLoad) Generating new server password.`,
  `obs_module_post_load: WebSocket server is enabled, starting...`,
  and `netstat` shows `0.0.0.0:4455 LISTENING` + `[::]:4455
  LISTENING`.

  Phase 4e: validate v5 round-trip from an external client.
- **Phase 4e -- v5 round-trip validated.** A v5 client
  (`scripts/probe-websocket.py`, ~140 lines, depends on the
  `websockets` Python package) now successfully connects to
  `ws://127.0.0.1:4455`, completes the obs-websocket v5 handshake
  (Hello -> auth challenge -> Identify -> Identified), issues a
  `GetVersion` request, and receives a full response listing 137
  available v5 requests, the libobs version (32.1.2), the
  obs-websocket version (5.7.3), platform info, and supported
  image formats. Disconnection is clean. Pulsar speaks v5 end-to-
  end.

  One additional fork patch was needed: `WebSocketServer._obsReady`
  defaults to `true` (vs `false` upstream). The upstream gate is
  flipped by `OBS_FRONTEND_EVENT_FINISHED_LOADING`, fired by the
  Qt frontend when its event loop has settled. With no frontend in
  Pulsar the event never fires, the gate never opens, and every
  request returned `RequestStatus::NotReady` (code 207). Pulsar
  has no "loading phase" to wait for -- libobs is initialised by
  pulsar-headless before the websocket server starts accepting
  connections, so requests are valid from the first `Identify`.
- Top-level `CMakeLists.txt` rewritten as a real build entry: the
  Pulsar root project now adds `plugins/pulsar-headless/` (via
  `PULSAR_BUILD_HEADLESS=ON` default) and reserves slots for
  `pulsar-websocket` (Phase 4) and `pulsar-multi-stream` (Phase 4)
  plugins. Top-level configure happens AFTER upstream finishes its
  own build — this CMakeLists does not build upstream/.
- `scripts/build-win.ps1` extended with a Pulsar-side build stage:
  after upstream's RelWithDebInfo build completes, configures and
  builds the top-level Pulsar CMake project. Output `pulsar.exe`
  lands next to `obs.dll` in
  `upstream/build_x64/rundir/RelWithDebInfo/bin/64bit/` so the
  Windows loader resolves libobs without touching `PATH`.
