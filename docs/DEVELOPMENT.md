# Build and test Pulsar

Read the [contributor guide](../CLAUDE.md) and use a dedicated checkout. The Windows build prepares a patched OBS tree inside `upstream` and can reset that submodule to its recorded commit before replaying patches. Keep local OBS edits elsewhere. For standalone work on the mixer or journal, use [Trinity's smaller build](trinity/README.md#run-without-a-renderer). The [Linux source build](linux-port/INSTALL.md) is separate.

## Windows prerequisites

| Tool | Purpose |
| --- | --- |
| Windows x64, Visual Studio 2022 Desktop development with C++, Windows SDK and ATL | Native worker, DirectShow, camera and encoder components |
| Git, access to the pinned OBS fork and nested repositories | Fetch the source. The [submodule URL](../.gitmodules) uses SSH. Configure a Git identity for patch application. |
| CMake 3.28+ and PowerShell | Build and package the native targets |
| Go 1.24+ | Build the [Trinity Go tools](../trinity/go.mod) |
| Node 18+ and npm | Compile and test the TypeScript workspaces. CI uses Node 20. |
| Python 3.11+ | Run build checks, contract tests and probes. The production engine runs without Python. |
| FFmpeg and ffprobe on PATH | Generate test inputs and inspect media |

Use a new PowerShell session at the repository root. Start in an isolated Python environment with `pytest`, `jsonschema`, `websockets` and `PyYAML` available. Some pixel probes additionally require Pillow.

```powershell
git submodule update --init --recursive
$env:PULSAR_BUNDLE_SKIP_POSTINSTALL = '1'
npm ci
npm run build
npm run lint
npm test
```

The workspace build compiles the client before its consumers. The skip setting avoids downloading a release during development. For runtime tests, point the launcher at the actual extracted directory.

## Check contracts without building OBS

```powershell
python scripts/handbook.py check
python -m pytest -q scripts/contracts tests/return-queue-safety tests/probe-take-latency tests/probe-dual-lane
python -m unittest discover -s scripts -p test_ci_native_cache.py
node --test tests/ux-251/consumer.test.mjs
pwsh -File scripts/test-pc-pack.ps1
```

The first command checks local Markdown links, section anchors and release references. It reads paths from Git, including untracked files that Git does not ignore. It runs in the pipeline even for documentation-only changes. Both packaging scripts use the same [handbook script](../scripts/handbook.py) to stage the ten Trinity guides. Keep links between these guides relative so they work offline. The script redirects source links to GitHub.

The contract suite reads the pinned OBS files. The [interaction fixture](../tests/ux-251/README.md) uses a deterministic feed. The [encoder pack](../scripts/encoder-validation/README.md) self-test includes failed attempts so that an earlier successful verdict cannot survive a failed rerun.

## Build the engine

```powershell
.\scripts\build-win.ps1 -Full
ctest --test-dir build -C RelWithDebInfo --output-on-failure
```

[The build script](../scripts/build-win.ps1) applies the [patch series](../patches/README.md), configures OBS without the Studio UI and stages the Pulsar modules. The default runtime directory is `upstream/build_x64/rundir/RelWithDebInfo`. Look for `bin/64bit/pulsar.exe`, `obs-plugins/64bit` and `data` there. Use `-Full` for the CEF runtime. Reserve `-Fast` for an existing compatible development cache.

If the compiler cannot find `atlbase.h`, `atlcomcli.h` or `atlstr.h`, install ATL for the active MSVC toolset. Check its `atlmfc/include` directory and the CMake cache. A reduced local build can omit QSV and DirectShow. CI treats missing ATL as a build failure. If startup fails, check `data/libobs`, dependencies and the first missing module before troubleshooting the WebSocket.

Run `python scripts/test-cef-provisioning.py` after applying [patch 0058](../patches/0058-fix-build-provision-cef-for-full-pulsar.patch). The test exercises the patched dependency helper with a local archive. A pristine OBS checkout skips CEF for a headless target, which fails the Full case.

A successful CTest exit can include hardware skips. Read the individual results and run the [real browser capture test](../packages/capture-pgm-compat/README.md) on the intended machine. Follow [qualification](QUALIFICATION.md) for cadence and receiver checks.

## Diagnose visual regressions

Use the [composition fixtures](../tests/fixtures/composition/README.md) to investigate scene geometry. The [144 Hz display harness](../tests/program-display-144/README.md) tests presentation at a specific display mode. It cannot certify 1080p60 output.

## Stage a distribution

After a fresh Full build in the default runtime directory, run the following from the source root. Packaging replaces the selected staging directory under `dist`. Keep recordings and installed copies elsewhere.

```powershell
.\scripts\package-win.ps1 -Variant light -SkipBuild -Zip
.\scripts\package-win.ps1 -Variant full -SkipBuild -Zip
python scripts/check-nv-filters-packaging.py --dist dist/pulsar-windows-x64-full-v5.0.1
python scripts/check-source-telemetry-bundle.py --bundle dist/pulsar-windows-x64-full-v5.0.1 --out build/telemetry.json
```

[The telemetry checker](../scripts/check-source-telemetry-bundle.py) inspects PE imports, exports and required capture modules. Check live source samples separately with [the telemetry probe](../scripts/probe-source-telemetry.py). Exercise the [installed runtime](OPERATIONS.md) after extracting each archive.

## Maintain the release

- Keep [VERSION](../VERSION), client and launcher versions, exact client dependencies and lockfile aligned. Keep [RELEASE_VERSION](RELEASE_VERSION) at the verified download version during a patch build. After verifying all six GitHub assets, update it together with the [distribution guide](DISTRIBUTION.md), [checksums](SHA256SUMS) and Full digests. The handbook rejects a gap larger than one patch.
- Keep native patches in the correct upstream repository and record them in the [inventory](LIBOBS-CHANGES.md). A clean patch replay only verifies application. Run native lifecycle checks for ABI changes.
- For a wire change, update the [schema and contract](contracts/README.md), handler, client, examples and rejection tests together.
- Read [the pipeline](../.github/workflows/pipeline.yml) before creating a tag. A version tag attaches the Windows archives, manifest and host tarballs to GitHub. Registry publication requires a separate manual tag dispatch with `enable_npm_publish`. Both Windows editions exercise the [Continuum replay contract](../trinity/continuum/tests/timeline.py) on the staged executable before compression. The external broadcast job is disabled. Neither a source merge nor packaging proves delivery to a host.
