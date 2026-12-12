# Install Pulsar on Linux

The original headless target was Ubuntu 24.04 x86_64 with OpenGL/EGL.
Use a real display server or Xvfb. The local tarball is unsigned. Keep
the executable, shared libraries, plugins, assets and manifest together.

## Install the runtime dependencies

```bash
sudo apt-get update
sudo apt-get install -y \
  libqt6widgets6t64 libavcodec60 libavformat60 libavutil58 \
  libswscale7 libswresample4 libx264-164 libva2 libva-drm2 libvpl2 \
  libpulse0 libpipewire-0.3-0t64 libwayland-client0 libegl1 libgl1 \
  libjansson4 libcurl4t64 libfreetype6 libfontconfig1 \
  libsrt1.5-openssl librist4 libvlc5 libv4l-0t64 libasound2t64 \
  libavdevice60 libavfilter9 libspeexdsp1 libmbedtls14 \
  libxcb-xinerama0 libxcb-composite0 libpci3 \
  xvfb
```

A missing dependency can prevent `obs-outputs` or `obs-ffmpeg` from loading.
Check the critical-module error before debugging WebSocket authentication.
The required set includes `obs-x264` and `rtmp-services`. NVENC requires the
driver library. VAAPI and QSV require device access. Start with x264 on a VM.

## Build from a dedicated checkout

Allow roughly 10 GB of disk and access to the pinned OBS fork. The script
can install build dependencies. It defaults to Debug. Use the same build
type for all stages. Optional `patchelf` removes build-host RUNPATH entries.

```bash
scripts/build-linux.sh --build-type RelWithDebInfo --package
```

See the [patch order](../../patches-linux/README.md) and [optional CEF build](BROWSER.md).
For the original 3.0.3 archive layout, run the following in a fresh directory
after providing `PULSAR_PASSWORD` through the local session environment.
Skip Xvfb when an appropriate display is already available.

```bash
tar -xzf pulsar-linux-x64-v3.0.3.tar.gz
cd pulsar-linux-x64-v3.0.3
Xvfb :99 -screen 0 1280x1024x24 -nolisten tcp &
DISPLAY=:99 PULSAR_PORT=4455 PULSAR_PASSWORD="$PULSAR_PASSWORD" PULSAR_RUNTIME_ROOT="$PWD/state" ./bin/pulsar
```

Wait for `PULSAR_READY`, authenticate and inspect actual modules. Shut down
with SIGTERM and check exit code 0. From the repository, verify a Debug
build or point the probe runner at an extracted executable.

```bash
ctest --test-dir ../pulsar-build --output-on-failure
scripts/run-probes.sh --exe /absolute/path/to/bin/pulsar
```

Verify loopback binding, authentication, duplicate lease refusal, module
registration, encoder inventory and shutdown. Test GPU presentation,
hardware encoding, virtual camera and accelerated CEF on suitable systems.
The [compatibility module](../../plugins/pulsar-linux-compat/README.md)
documents the differences from Windows.

## Port history

[OBS](ETAPE1.md) · [Bootstrap](ETAPE2.md) · [Plugins](ETAPE3.md) ·
[Encoders](ETAPE4.md) · [EGL](ETAPE5.md) · [Filters](ETAPE6-7.md) ·
[Packaging](ETAPE7-8.md) · [Follow-up](CONTINUATION-1-4.md)
