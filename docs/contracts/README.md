# Which interface should I use?

| Task | Entry point | Success condition |
| --- | --- | --- |
| Start or stop the engine | [Host lifecycle](../PRISM-EMBEDDING.md) | The expected process authenticates, then releases its own runtime directory on shutdown. |
| Discover inputs, encoders and outputs | [WebSocket reference](../PROTOCOL.md) · [coverage list](../../scripts/contracts/capability-coverage.json) | The requested feature is available and a readback or a recording confirms its effect. |
| Switch Preview to Program | [Scene switch v1](../../scripts/contracts/scene_switch_v1/README.md) · [schema](../../scripts/contracts/scene_switch_v1/schema.json) | `TakeCommitted` identifies the new frame and lane mapping. |
| Configure a clip or replace a scene within a lane | [Media transitions](configurable-transitions.md) | The media is ready and the completion event matches the operation. |
| Check the mix across a cut | [Program audio](program-audio.md) | The encoder stays on the expected bus and decoded audio is continuous. |
| Feed a clocked mix, journal it or publish it | [Trinity](../trinity/README.md) | Verify source time, applied changes, encoded output and receiver observations separately. |
| Validate an external overlay signal | [Overlay fixture](../../scripts/contracts/scene_control/README.md) | The consumer accepts a bounded payload. A host still has to request a switch. |

## Changes that cross a process boundary

Keep the wire schema, native handler, [typed client](../../packages/pulsar-client/README.md) and fixtures in sync. Use a new contract version for incompatible shapes or semantics. Test stale revisions, retries and disconnects alongside a successful command. The [switching guide](../architecture/switch-authority.md) defines who can report each result.
