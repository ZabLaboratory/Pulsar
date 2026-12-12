# Check NVIDIA effect dependencies

[pulsar-nv-secure-load.h](pulsar-nv-secure-load.h) is the header-only
policy shared by the Windows effect module, the
[capability reporter](../pulsar-multi-stream/README.md) and native tests.
Use `GetCapabilities` to inspect the worker's actual SDK findings.
The [AR adapter](pulsar-nvar-load.h) and [NVML query](pulsar-nvidia-gpu.h)
serve separate purposes. A GPU usage reading cannot establish SDK readiness.

## Interpret the probe

| SDK | Candidate directory | Minimum and additional requirements |
|---|---|---|
| AFX | `NVAFX_SDK_DIR` | 1.6.1.2, audio library and three required model packages |
| VFX | `NV_VIDEO_EFFECTS_PATH` or the system Program Files location for NVIDIA Video Effects | 0.7.6.0, effect and image libraries and a valid models directory |
| AR | The system Program Files location for NVIDIA AR SDK | 0.8.7.0, pose and image libraries and a valid models directory |

The loader checks the SDK and model directories, rejects operator-writable
locations and requires readable versions. It uses absolute library paths
and restricts dependency search to the DLL directory and System32. Keep
the SDK in a protected installation and leave DLLs out of the application
directory.

`pulsar_nv_module_should_load` requires usable **AFX or VFX**. AR alone
cannot open that gate. Check each registered filter and its own models
before enabling a control. The non-Windows stub reports the SDKs unavailable.
See [Linux alternatives](../pulsar-linux-compat/README.md).

## Verify operation

The [native probe](../../tests/nv-probe/) checks the loading policy.
For installed SDKs, use the [effects probe](../../scripts/probe-nvidia-effects.py),
[video comparison](../../scripts/probe-nvidia-video-parity.py) and
[AR comparison](../../scripts/probe-nvidia-ar-parity.py) as applicable.
Check zero-intensity bypass, processing after a settings change and
cleanup during loading. Split comparison can reach Program. Use an
isolated worker. See [OBS patches](../../docs/LIBOBS-CHANGES.md) for
the native loading, audio and render-demand behavior.
