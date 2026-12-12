# Linux source build

**Qualification pending.** GitHub distributes Windows binaries for 5.0.0. These instructions target Ubuntu 24.04 x86_64 with OpenGL/EGL and a real display server or Xvfb. The local tarball is unsigned. Keep its executable, libraries, modules, data and manifest together.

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

## Build and exercise the staged runtime

Use a dedicated source checkout with Git access to the pinned OBS fork. The script can install build dependencies. Pass `--skip-apt` on a prepared machine. Add `--with-browser` for the optional CEF build. The packager needs Python 3 to stage the guides. If available, `patchelf` removes build-host RUNPATH entries.

```bash
bash scripts/build-linux.sh --build-type RelWithDebInfo --package
ctest --test-dir ../pulsar-build-relwithdebinfo --output-on-failure
bash scripts/run-probes.sh --exe "$PWD/dist/pulsar-linux-x64-v5.0.0/bin/pulsar"
```

Check the probe results for loopback binding, authentication, refusal of duplicate leases, module registration, encoder inventory and shutdown. Test GPU presentation, hardware encoders, virtual cameras and accelerated CEF separately on the target machine. A software display can only cover part of that path.

See `patches-linux/README.md` and `plugins/pulsar-linux-compat/README.md` in the [source repository](https://github.com/ZabLaboratory/Pulsar) for patch order and platform differences.
