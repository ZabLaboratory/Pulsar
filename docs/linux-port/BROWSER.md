# Optional Linux browser sources

The port uses CEF 127.3.5 with Chromium 127.0.6533.120. The Linux fetch
script checks the archive and extracts under `.deps`. A provisioned build
can set `PULSAR_CEF_ROOT`. CMake builds the wrapper, links the Linux OBS
libraries and stages the helper, `libcef.so`, graphics libraries, snapshots,
locales and resources. Keep them together.

```bash
scripts/build-linux-fork.sh --skip-apt
scripts/build-linux-pulsar.sh --with-browser
PULSAR_EXPECT_BROWSER=1 scripts/run-probes.sh -- probe-browser-linux.py
ctest --test-dir ../pulsar-build --output-on-failure
```

Use `--skip-apt` only after installing prerequisites. Verify `browser_source`
registration, CEF initialization and screenshot content. The December 11 VM
trial recorded a 0.973 blue ratio at 640×360 through software OnPaint.
Accelerated DMA-BUF textures require a compatible CEF build and real GPU
qualification. The default [Linux build](INSTALL.md) omits CEF.

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/linux-port/BROWSER.md)
