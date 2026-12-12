# @clodocapeo/pulsar-bundle-full

Use Full when a Windows x64 host needs browser sources, native text, VLC
or NVIDIA effects. It implements the same [launcher contract](../pulsar-bundle/README.md)
as Light and re-exports the [TypeScript client](../pulsar-client/README.md).

## Install the Full runtime

Use Node 18+ with ESM. Get the two tarballs below and
`pulsar-windows-x64-full-v5.0.0.zip` from [GitHub v5.0.0](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.0).
Version 5.0.0 is unavailable on the public npm registry. Verify the
[release hashes](../../docs/DISTRIBUTION.md), put both tarballs in the
host's `vendor` directory and extract the Full ZIP into a new directory.
The [Prism guide](../../docs/PRISM-EMBEDDING.md) includes the manifest,
archive check and packaging steps.

```powershell
$env:PULSAR_BUNDLE_SKIP_POSTINSTALL = '1'
npm install --save-exact ./vendor/clodocapeo-pulsar-client-5.0.0.tgz ./vendor/clodocapeo-pulsar-bundle-full-5.0.0.tgz
```

Set `binariesPath` to the directory containing `bin/64bit/pulsar.exe`.
Without this option the launcher uses `binaries` in the installed package.
Its [postinstall script](scripts/postinstall.mjs) can download the Full
archive when enabled. A network failure can leave that directory empty
even if npm reports success.

## Check the deployed modules

```js
import { spawn } from "@clodocapeo/pulsar-bundle-full"

const runtime = await spawn({
  binariesPath: "C:/Broadcast/Pulsar/5.0.0/full",
  readyTimeoutMs: 60_000,
  env: { PULSAR_LEGACY_ALIAS: "dedicated" }
})
try {
  const { inputKinds } = await runtime.client.obs.call("GetInputKindList")
  if (!inputKinds.includes("browser_source")) throw new Error("CEF unavailable")
  console.info(inputKinds)
} finally {
  await runtime.shutdown()
}
```

| Module | Check after registration |
| --- | --- |
| `pulsar-browser.dll` | Keep one browser loader alongside `pulsar-browser-page.exe`, `libcef.dll`, locales and resources under `obs-plugins/64bit`. Verify first paint and subsequent motion in recorded Program frames. |
| `obs-text.dll` and `text-freetype2.dll` | Select a registered input kind and inspect glyphs with the installed font. |
| `vlc-video.dll` | Check libVLC availability and decode the intended media on the target machine. |
| `nv-filters.dll` | Check `GetCapabilities` and exercise the selected filter. SDK files, models and hardware availability require separate verification. |

Use [capture paths](../../docs/architecture/capture-paths.md) to choose
between normal input authoring and managed replacement. The
[capture test](../capture-pgm-compat/README.md) compares animated, black and
frozen pages. A source may register while its page remains black. The test uses an
HTTP 404 as its black control and measures the resulting frames.

Set durable recording and log directories before production. Stop outputs
and retain files before `shutdown()` cleans up generated state. Keep native
files outside `app.asar`. The launcher is [GPL-2.0-or-later](LICENSE).
