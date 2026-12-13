# Pulsar 5.0 handbook

[Download](../README.md#get-pulsar) · [Check a build](DISTRIBUTION.md) · [Release status](STATUS.md) · [Operate a show](OPERATIONS.md)

## Choose a starting point

| I want to… | Read | Check the result |
| --- | --- | --- |
| Install a Windows runtime | [Full or Light](DISTRIBUTION.md) | Verify the [digests](SHA256SUMS) and run [the version check](../README.md#check-the-runtime). |
| Connect an application | [Host lifecycle and Prism](PRISM-EMBEDDING.md) · [WebSocket API](PROTOCOL.md) | Authenticate a child and inspect its capabilities. |
| Prepare a shot and put it on air | [Switch ownership](architecture/switch-authority.md) · [Wire contract](../scripts/contracts/scene_switch_v1/README.md) | Match the frame and revisions in `TakeCommitted`. |
| Play a transition | [Media configuration](contracts/configurable-transitions.md) · [Example clip](../scripts/assets/README.md) | Wait for decoder readiness and inspect the cut in a recording. |
| Keep the mix continuous | [Program audio](contracts/program-audio.md) | Verify route identity, timestamps and decoded channels. |
| Mix sources or change encoders | [Trinity](trinity/README.md) · [Studio rehearsal](../trinity/studio/README.md#rehearse-a-show) | Check the journals, real-time counters and received frames independently. |
| Change an earlier input and see the new outcome | [Continuum replay](trinity/continuum-replay.md) · [Vector Cup in Orion](https://github.com/ZabLaboratory/Orion/tree/main/cmd/vector-cup) | Check the sealed track, the edited branch and both outcomes. |
| Diagnose a failed start or a lost feed | [Operations](OPERATIONS.md) | Correlate the runtime, destination and attempt before retrying. |
| Test a 1080p60 profile | [Qualification](QUALIFICATION.md) · [Encoder tools](../scripts/encoder-validation/README.md) | Compare output cadence, frame identity and audio for the entire test window. |

## Find the implementation

| Question | Guide | Source or test |
| --- | --- | --- |
| Where does a frame go? | [Live Program](ARCHITECTURE.md#live-program) · [Trinity media paths](ARCHITECTURE.md#trinity-media-paths) · [Capture paths](architecture/capture-paths.md) | [Plugins](../plugins/README.md) · [Trinity components](../trinity/README.md) |
| Who owns an editable replay? | [Continuum data flows](ARCHITECTURE.md#continuum-data-flows) · [Connector ownership](ARCHITECTURE.md#interactive-replay-and-connector-ownership) | [Continuum timeline](../trinity/continuum/README.md#rehearse-a-different-decision) |
| What crosses the process boundary? | [Contracts](contracts/README.md) · [Distribution policy](../LICENSE-INVARIANTS.md) | [Client](../packages/pulsar-client/README.md) · [Full](../packages/pulsar-bundle-full/README.md) · [Light](../packages/pulsar-bundle/README.md) |
| How can I observe Program? | [Recording and replay](PROTOCOL.md#record-and-replay) | [Capture checks](../packages/capture-pgm-compat/README.md) · [Frame correlation](../packages/pgm-correlator/README.md) |
| How do I change a native component? | [Build and test](DEVELOPMENT.md) · [OBS inventory](LIBOBS-CHANGES.md) | [Windows patches](../patches/README.md) · [Linux patches](../patches-linux/README.md) |
| What about another platform? | [Platform status](STATUS.md) | [Linux source build](linux-port/INSTALL.md) |

Use the status page to decide whether a deployment matches the tested scope. The component guides explain how to reproduce a check and which observations still require local hardware.
