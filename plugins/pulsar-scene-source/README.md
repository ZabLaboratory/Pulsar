# Replace a managed browser page

Use this compatibility module only for a worker whose capture consists of
one managed page. **Replacement can change Program immediately.** For
scene-local edits or a staged Take, use the
[capture guide](../../docs/architecture/capture-paths.md).

[plugin-main.cpp](src/plugin-main.cpp) registers `pulsar-scene`. Send its
requests through [CallVendorRequest](../../docs/PROTOCOL.md). Check
`browser_source` in `GetInputKindList` before attempting replacement.

## `SetCaptureSource`

| Input | Meaning |
|---|---|
| `kind` and `url` | Require `browser_source` and a nonempty trusted URL. |
| `width`, `height`, `fps` | Missing or nonpositive values default to 1920, 1080 and 60 respectively. |
| `reroute_audio` | Defaults to false. Enable to route page audio through OBS. |
| `css` | Optional injected CSS. |

The module creates a fresh browser with custom frame rate, webpage control
level zero and `shutdown` disabled. A page can keep running while hidden.
Use the [browser trust and lifecycle guide](../pulsar-browser/README.md)
before choosing a URL.

The handler validates the current scene and sweeps managed items from the
current and enumerated scenes. It recognizes `PulsarCapture` and
`PulsarSceneSource` including numeric name variants. Reserve those names.
The handler retires old names, adds the new visible item and binds channel
0 to its scene. A `scene_add_failed` response can arrive **after** removal.
Inspect the graph before retrying.

Check `error` for `kind_not_supported`, `url_required`,
`browser_source_unavailable`, `no_current_scene`, `current_source_not_a_scene`
or `scene_add_failed`. Success echoes capture settings and `removed_prior`,
the count of removed items. Verify a changing image in Program.

## `GetCaptureSource`

This request reads the last successful replacement snapshot. Before the
first success, `window_capture` and `last_change_unix` of zero describe
the initial state. They provide no information about actual window pixels.
After a replacement, compare the snapshot with the live scene inventory.

The [name drift probe](../../scripts/probe-scene-name-drift.py) checks
repeated replacement. The [webpage control probe](../../scripts/probe-webpage-control-level.py)
checks the managed browser policy.
