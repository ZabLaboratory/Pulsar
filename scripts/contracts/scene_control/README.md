# Overlay signal fixture

The [validator](./__init__.py) exercises a host integration in which an overlay hides a scene change. A producer writes one scalar leaf at `__inputs.blue.<slug>.scene_control`. An overlay renderer plays the animation and a controller schedules the cut while the cover is opaque. This is a test contract for external components. Pulsar's native switching interface is [scene switch v1](../scene_switch_v1/README.md).

## Payload

```json
{
  "target_scene": "scene-screen-2",
  "overlay": {
    "kind": "wipe-cover",
    "reveal_ms": 250,
    "hold_ms": 200,
    "retract_ms": 250
  },
  "cut_at_ms": 300
}
```

The cover is opaque from 250 to 450 ms. The cut at 300 ms falls inside that interval. Validate the object and serialize it as a JSON string with `encode_scene_control_leaf`. Parse and validate it with `decode_scene_control_leaf` before acting.

- Match one slug and the exact port. Use the consumer's allowlist for target scenes and overlay kinds.
- Use integer times in milliseconds. Phase durations range from 1 to 20,000. The cut ranges from 0 to 20,000 and must fall between `reveal_ms` and `reveal_ms + hold_ms` inclusive.
- Reject extra fields at either level, including native commands, file paths and asset IDs. Issue no command when validation fails.

## Check the shape

Run `python -m pytest scripts/contracts/scene_control` from the repository root. The [accepted](fixtures/valid.json) and [rejected](fixtures/malicious.json) cases cover values and paths. When the sibling producer cannot be imported the test uses its local path model. Timing on the actual display requires a separate rehearsal.
