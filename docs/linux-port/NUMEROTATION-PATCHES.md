# OBS patch allocation

Allocate one new number across branches and platforms before authoring a
change. Preserve legacy filenames, including the paired 0022 and 0046
entries. A port of the same behavior can share the logical number in a
separate platform stack. Keep the [inventory](../LIBOBS-CHANGES.md),
build scripts, tests and patch headers consistent.

| ID | Change | Target |
|---|---|---|
| 0065 | D3D11 Program presentation queue | Windows |
| 0066 | Keyframe request, formerly IDR prototype 0065 | Both |
| 0067 | QSV v1 ROI, formerly prototype 0066 | Both |
| 0068 | EGL presentation, formerly 0067 | Linux |
| 0069 | POSIX return queues, formerly 0068 | Linux |
| 0070 | VAAPI ROI | Linux |
| 0071 | Audio and render synchronization | Linux |

Use the [Windows order](../../patches/README.md) and [Linux order](../../patches-linux/README.md)
for replay. Verify the full ordered stack from each pin, with nested browser
patches in their own repository. Historical prototype numbers cannot identify
current files.
