# Who owns a Take?

Pulsar can run under any host that implements its authenticated local protocol. The host decides whether a requested change is allowed. The engine executes the change on its video clock. The receiver can show when the result reaches the destination.

| Observation | What it establishes | Safe host action |
| --- | --- | --- |
| `GetState` | Runtime ID, roles, revisions and availability | Bind the action to this process and target the inactive lane. |
| `PrepareAccepted` | The engine accepted the target and advanced Preview | Wait for `PreviewReady` for that preparation. Leave the Program indicator alone. |
| `PreviewReady` | The prepared target is available | Send `Take` with the same intent and the prepared command ID. |
| `TakeAccepted` | Work is pending | Freeze conflicting edits. Keep the previous on-air indicator. |
| `TakeCommitted` | The frame boundary changed the roles | Match the command, intent, revisions, `frame_id` and `pts_ns`. Display the returned `role_map`. |
| `TakeAborted` or rejection | The attempted switch did not commit | Read the reason and current state. Reprepare only when needed. |

A timeout at the caller leaves the outcome unknown. Query the same runtime before retrying. An exact retry uses the same command identity and body. When the runtime ID changes, discard cached expectations and reconcile the visible output before a new action.

## Example with an external controller

In a coordinated deployment Prism can forward an operator action to Orion. Orion handles admission and desired state, and Solar or Vision can prepare the visual source. The controller forwards the admitted operation once. Running a second switch path from the UI can duplicate the action. The WebSocket handshake alone cannot establish that an external controller gave approval.

Use the [wire examples](../../scripts/contracts/scene_switch_v1/fixtures/examples.json) to correlate events. Check [Program audio](../contracts/program-audio.md) and [decoded video](../QUALIFICATION.md) independently.
