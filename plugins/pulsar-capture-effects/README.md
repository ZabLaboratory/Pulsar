# Compose scene-owned capture layers

Use this module to frame, paint and combine existing inputs in one scene.
The input owner keeps the physical device. The
[frontend](../pulsar-frontend-stub/README.md) retains Preview and Program
routing. A successful appearance commit can affect a visible scene
immediately. Stage on the intended Preview scene before a production Take.

[The module](src/capture-effects.cpp) registers two GPU filters,
`pulsar_capture_effects` and `pulsar_object_blend`, and owns the
`pulsar-capture-effects` vendor. Use [CallVendorRequest](../../docs/PROTOCOL.md)
and inspect the nested result for every mutation.

## Frame and paint one capture

1. Resolve the host scene, direct item, input and appearance wrapper on the
   current worker. `CommitAppearance` expects `sceneName`, an `inputName`
   starting with `ZabCapture:`, a `layer` beginning with that input name
   followed by `:appearance:`, and a complete `settings` snapshot.
   Supply `itemId` for the outer item and `innerId` for the input inside
   the wrapper. Set `visible` explicitly. `boundsType` selects inner fit,
   outer fit or stretch and `blendMode` selects the outer OBS blend.
   The handler validates identities before changing the scene.
2. Keep device and operator filters on the original input. The wrapper's
   `prism/capture-effects` slot must be free or contain the expected filter.
   A foreign filter using that name causes a refusal.
3. Set source crop, fit, alignment and `source_zoom` (0.1–10). The inner
   `content_box_x`, `content_box_y`, `content_box_width` and
   `content_box_height` describe the content inside the outer block.
   Omitted geometry returns to defaults on the next commit. Positive
   fractional dimensions survive layout. The render target rounds up
   the padded extent. The video tick recalculates fit on input size changes.
4. Apply up to 32 ordered effects. The [embedded shader](src/capture-effects.effect)
   handles premultiplied alpha, shadows, blur, noise, texture and glass.
   Radius is bounded to 100 and padding to 512 pixels. `clip_effects`
   reapplies the outer clip after paint. Up to 32 `ancestor_clips` add
   projected rectangle coverage. An empty stack still applies framing.
5. For staged group composition, set `preserveDirect` to true. This keeps
   the direct item available and the wrapper hidden until the group swap.
   Ordinary appearance admission can remove the direct reference.

Backdrop paint samples visible items below the layer in the immediate
parent. The filter keeps a weak parent reference. The video tick resolves
a missing parent outside the render locks. A valid binding survives a rename.

`CommitObjectBlend` targets an existing `ZabSolarBlend:<sceneName>:`
layer. It sets normal scene-item blending with sRGB conversion disabled
for the encoded contribution. Apply the authored blend in the filter.

## Build a group plan

[Plan validation](src/group-composition-plan.cpp) checks the protocol,
current `runtimeInstanceId`, `sceneName`, positive `generation`, `planHash`
and graph. Limits include 256 groups, 2,048 children in total and 2,048
replaced items. [Source validation](src/group-composition-source-validation.cpp)
checks the actual bindings. Match scene item IDs on this worker.

| Protocol | Coordinates and appearance |
|---|---|
| `pulsar.group-composition/1` | Omitted `coordinateSpace` defaults to `owner-local`. Also accepts `global-scene-texels`. Group masks stay null and group blend stays normal. |
| `pulsar.group-composition/2` | Requires `global-scene-texels`. A group or capture can reference a live alpha mask and carries an explicit `blendMode`. Root appearance is honored. |

In global coordinates, the root defines the viewport. Solar bands already
contain transformed pixels. Use integer placement matching the cropped
atlas dimensions exactly. [World sources](src/group-composition-world-source.cpp)
apply the full affine to live captures, including shear and rotation.
Keep each group's ordering, visibility and opacity. Applying an authored
owner transform a second time would move the rasterized content.

A mask references `sceneItemId`, `crop` in source pixels and `rect` in
global texels. The cropped dimensions must exactly match the integer
rectangle. Missing, stale, unready or resampled masks are refused.
Coverage uses alpha and multiplies local opacity once before blending.
Supported modes are normal, multiply, screen, hard-light, soft-light,
overlay, darken, lighten, difference, exclusion, color-dodge, color-burn,
hue, saturation, color and luminosity. `plus-lighter` is excluded.

## Commit, reconcile and reset

[Group composition](src/group-composition.cpp) owns the active tree, its
generation and the atomic visibility swap.

- Send `CommitGroupComposition` with the plan. Unchanged geometry or a
  translation-only capture edit can reuse a validated tree at a higher
  generation. Changes to masks, opacity, ordering or source identity
  require full staging. A new atlas image can retain the same plan hash.
- For global plans, `retiredCaptureSceneItems` can retire up to 4,096
  unique wrapper IDs from the prior bindings during the swap. Each must
  still identify the original scene wrapper and be absent from the new
  graph. Exclude groups and direct physical inputs. Check the returned
  manifest before releasing sources. Never delete those items twice.
- If the reply is lost, send `ReadGroupComposition` with `sceneName` and
  `runtimeInstanceId`. Compare `active`, `sceneUuid`, `generation`,
  `planHash` and `retiredCaptureSceneItems`. A scene without a prior
  generation reports zero. Reading performs no repair.
- Exact replay requires the matching active generation, hash, protocol,
  coordinate space, runtime and item manifests. A removed or moved root
  can produce `active-root-replaced`. Reinspect the scene instead of
  treating an earlier acceptance as proof of the current graph.
- `ResetGroupComposition` for an active graph requires the matching
  runtime, scene and generation. It restores the retained original
  visibility and removes generated items. Readback keeps the generation
  with `active` false. Use a higher generation for the next install.

## Check the result

Run against disposable inputs. Compare pixels before and after a refused
replacement as well as a successful update.

| Check | Probe |
|---|---|
| Paint, framing and fractional geometry | [Effects](../../scripts/probe-capture-effects.py) and [framing](../../scripts/probe-capture-framing.py) |
| Projected clips and callback lifetime | [Ancestor clips](../../scripts/probe-capture-ancestor-clips.py) and [parent lifecycle](../../scripts/probe-capture-parent-lifecycle.py) |
| Group order, opacity, masks, reset and removal | [Group composition](../../scripts/probe-group-composition.py) |
| Integer placement, transforms and refusal | [Global texels](../../scripts/probe-global-texel-composition.py) |

Synthetic source checks cover the rendering path. Confirm live device
recovery, CEF content, a committed Take and the encoded output separately.
