# Pulsar Trinity

The August 2026 production design separates three questions. Pulsar
5.0 uses Go controllers, a native C++ mix engine and a Windows
Program input.
For build commands, actual flags, supported transports and tests, start
with the [native implementation](../../trinity/). The Windows bundles include the native tools.
Python is reserved for scripts and tests.

| Question | Component | Design records |
|---|---|---|
| Which samples were available? | [Concordia](concordia.md), `pulsar-concordia` | [First trial](concordia-mvp.md), [media store](concordia-complet.md), [hardware](concordia-hardware.md), [NDI](concordia-ndi.md), [timing](concordia-ptp2110-soft.md), [security](concordia-security.md) |
| What did the engine execute? | [Continuum](continuum.md), [C++ module](../../plugins/pulsar-continuum/README.md) | [Journal](continuum-mvp.md), [replay and retention](continuum-complet.md), [Orion boundary](continuum-orion-contract.md) |
| Can publication survive a worker change? | [Theseus](theseus.md), `pulsar-theseus` | [First handoff](theseus-mvp.md), [publisher design](theseus-complet.md), [alignment](max-egress-frameaccurate.md) |

## Local entry points

The default Pulsar build includes Trinity and requires Go 1.24 or newer.
For the Go commands below, work from `trinity/`. The optional
[Concordia CLI](../../trinity/concordia/README.md) records access units in
SQLite and serves independent loopback MPEG-TS readers. RTMP and SRT
ingest use an external FFmpeg process. The [Theseus service](../../trinity/theseus/README.md)
accepts local H.264/AAC contributions and reads distinct ingest and
destination credentials over a private pipe or an operator-selected helper.
These services start independently of the renderer.

[Studio](../../trinity/studio/README.md) reads local gateways or files
and sends frame-addressed commands to a [cell](../../trinity/cell/README.md)
or a [mirrored pair](../../trinity/twin/README.md). Cells own the clock,
media selection, M/E and per-frame journal. Encoders and the publisher
remain downstream. The control client needs no identity SDK.

```sh
go build -mod=readonly -o pulsar-concordia ./concordia
go build -mod=readonly -o pulsar-theseus ./theseus
go test -mod=readonly ./...
```

Use `.exe` output names on Windows. The C++ [Continuum component](../../trinity/continuum/)
can also be built separately. Read its integration instructions before
starting a show.

## A camera change

An external controller admits an intent. The production worker prepares
the requested view from a known source and epoch, then commits the route at
a frame boundary. Join the intent, selected input cursors and actual Program
frame. Check what each output received independently. A publisher can keep
a downstream session across a worker handoff only if the replacement stream
is compatible and the downstream endpoint accepts it.

WebSocket carries control and observations. Media needs separate transport,
buffering, clocks and backpressure. Keep the source registry and publication
lifetime independent of the worker being replaced. The [integration plan](integration.md)
explains how to test this. The [December VM trial](max-integration.md)
predates the native port and cannot qualify it.

## Proposed qualification stages

1. **Four synthetic sources.** Mix synchronous and asynchronous clocks.
   Require zero wrong-frame Cuts, explain every repeat and drop, recover
   worker state and preserve the source registry. If libobs obscures selected
   sample identity, isolate it as a compatibility worker before scaling.
2. **Eight inputs.** Qualify a mix/effects bank, two keyers, Cut/dissolve,
   Program audio, multiview, tally, a short frame ring and planned handoff.
3. **Sixteen inputs.** Exercise PTP, network A/B, gateways, compressed ISO,
   auxiliary feeds, active and standby workers and a reconstructible edit
   decision list. Require a 24-hour soak with loss and recovery trials.
4. **Thirty-two inputs.** Distribute storage, separate multiview and shard ISO.
   Run 72 hours with repeated node and worker loss. Refuse admission without
   spare capacity for one failure.

These are design gates. Publish resolution, frame rate, codec, receiver count,
redundancy, ISO load and CPU/GPU/NIC/storage headroom with any capacity claim.
Gateways own device drivers and external routing. A PTP grandmaster, SDI
infrastructure and a standards-compliant broadcast network need separate proof.
