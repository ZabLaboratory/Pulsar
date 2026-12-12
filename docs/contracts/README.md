# Contracts and ownership

| Contract | Authority | Host responsibility |
|---|---|---|
| [Scene-switch v1](../../scripts/contracts/scene_switch_v1/README.md) | The frontend registers `pulsar-scene-switch`. It owns frame commits and role mapping. | Call `Prepare`, then `Take` or `Abort` through `CallVendorRequest`. Preserve command IDs, intent IDs and expected revisions on retry. |
| [Embedding](../PRISM-EMBEDDING.md) | The host owns the child process, private directories, release verification and credentials. | Verify SHA-256 and executable version. Never mix revisions, flatten the bundle, load upstream `obs-browser.dll` alongside Pulsar or embed native code in `app.asar`. |
| [Scene authoring](../../scripts/contracts/scene_control/README.md) | The host describes the desired scene. | Keep baseline edits separate from a transactional Take. |
| [Configurable transitions](configurable-transitions.md) | The transition contract governs accepted parameters. | Discover support before opting in. |
| [Trinity](../trinity/README.md) | The journal, media timeline and publisher have separate responsibilities. | Correlate actual inputs, commit and output. |

Orion owns `orion.scene-control.v1` and `orion.lane-commit.v1`. Its decision
precedes the [Pulsar media commit](../architecture/switch-authority.md).
Solar and Vision render Lumencast scenes. Pulsar consumes media and does
not parse LSML. For the wire format, read the [runtime protocol](../PROTOCOL.md).

Pulsar follows SemVer. Record changes in the [changelog](../../CHANGELOG.md).
A change to the versioned scene-switch contract requires an ADR and a contract
version change.
