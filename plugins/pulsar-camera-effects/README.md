# Apply a source vignette

[camera-effects.cpp](camera-effects.cpp) registers `pulsar_vignette_filter`.
It darkens RGB toward the edges of the source and preserves alpha.
Preview and Program share the change when they share the source. For paint
limited to one scene, use [capture effects](../pulsar-capture-effects/README.md).

1. Confirm the filter with `GetSourceFilterKindList` on the target worker.
2. Attach the filter to the selected source through the
   [filter API](../../docs/PROTOCOL.md). The native implementation bounds
   the values and embeds the GPU shader in the module.
3. Compare the center and corners on a known image, then disable the filter
   or set `amount` to zero to check bypass.

| Setting | Range | Default |
|---|---|---|
| `amount` | 0–1 | 0.35 |
| `radius` | 0.1–1.5 | 0.65 |
| `softness` | 0.01–1 | 0.5 |

The [camera effects probe](../../scripts/probe-camera-effects.py) exercises
pixel values, transparency, updates, stacking, removal and shutdown with
synthetic inputs. Check physical camera availability separately.
