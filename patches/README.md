# Apply the Windows OBS patches

[build-win.ps1](../scripts/build-win.ps1) reads the `upstream` gitlink
from the Pulsar index. Use `git ls-files --stage upstream` to check the
pin. Follow the [build guide](../docs/DEVELOPMENT.md) in a dedicated checkout.
Export any work inside generated OBS directories first. Reconstructing the
series can reset those directories.

## Understand the order

The script sorts complete filenames and applies each set with
`git am --keep-non-patch`. The Windows series contains 64 files.

1. Apply the 63 names without `obs-browser` to the OBS root.
2. Apply [0006](0006-obs-browser-software-osr-and-helper.patch) in the
   separately pinned `upstream/plugins/obs-browser` submodule. The full
   Windows runtime builds the [Pulsar browser](../plugins/pulsar-browser/README.md)
   separately and removes duplicate upstream loaders.

Both `0022` and `0046` identify two files each. Preserve every full name.
The [Linux build](../patches-linux/README.md) selects its own sequence.
It has distinct copies of 0066 and 0067.

## Change and check a patch

- Look up the owning module and affected files in the
  [complete inventory](../docs/LIBOBS-CHANGES.md). Keep changes that only
  require public libobs APIs in the [native components](../plugins/README.md).
- Export a reviewable mail patch with a four-digit prefix and descriptive
  name. Explain the behavior and why it requires upstream internals.
  Update the inventory and assess whether Linux needs the same change.
- The script compares the pin, patch fingerprint, resulting HEAD and
  checkout state for reuse. Use `-RefreshPatches` to force replay on a
  disposable build tree. Resolve failures at the first differing file.
- Rebuild dependent modules against the resulting headers. Test startup,
  changed behavior and shutdown on the target package. A clean replay
  alone says nothing about ABI compatibility or media output.
