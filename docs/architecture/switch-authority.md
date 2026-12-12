# Live switching authority

The [Orion decision](https://github.com/ZabLaboratory/Orion/blob/main/docs/architecture/switch-authority.md)
owns cross-product policy. This page defines Pulsar's part of the workflow.

| Actor | Responsibility |
|---|---|
| Prism | Forward operator intent to Orion and display observed state. Do not send an independent Take directly to Pulsar. |
| Orion | Admit the signed capsule, run Blue and decide desired Program and Preview through `orion.scene-control.v1` and `scene-intent` (`take-on-air` or `prepare-preview`). |
| Solar / Vision | Prepare the hidden frame and acknowledge rendering. |
| Pulsar | Execute an admitted media switch through `pulsar.scene-switch.v1`. Only Pulsar publishes the committed `role_map` and `TakeCommitted`. |

Keep `orion.lane-commit.v1` coordination separate from the media commit.
An authenticated loopback connection identifies a host. It cannot by itself
prove Orion admission. The host integration must enforce the decision path.

A request acknowledgement or UI change does not establish a switch. Check
the commit event's frame identity. After a disconnect, reconcile state and
command identity before any retry. The end-to-end regression for Orion #398
must reject a Program delta caused by `prepare-preview` and a Take without
an admitted intent. Verify encoded output separately.

See [wire behavior](../PROTOCOL.md) and [embedding](../PRISM-EMBEDDING.md).
