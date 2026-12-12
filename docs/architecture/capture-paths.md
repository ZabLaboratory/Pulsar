# Choosing a capture path

For new composed scenes, use the browser for web content and native capture
effects for scene-owned appearance. Freezing the legacy replacement path is
the proposed maintenance policy. Existing consumers still need compatibility.

| Component | Use | Consequence |
|---|---|---|
| [Browser](../../plugins/pulsar-browser/README.md) | Render a Solar page through CEF in the full Windows package. | Check the actual source registration and browser lifecycle. |
| [Capture effects](../../plugins/pulsar-capture-effects/README.md) | Apply framing, authored paint, clipping and group composition to existing layers. | Keep device ownership and Take authority separate from appearance. |
| [Legacy scene source](../../plugins/pulsar-scene-source/README.md) | Replace the managed browser capture with `SetCaptureSource`. | The helper removes earlier managed items across scenes. Never use it to update one layer of a composed scene. |

Before migration, identify all callers and compare scene-item identity, source
lifetime, order, effects and on-air pixels across a Take. Verify capabilities
and `GetInputKindList` on the target build. A DLL in an archive proves only
that it was packaged. Retiring the legacy vendor requires a separate decision
and consumer migration.
