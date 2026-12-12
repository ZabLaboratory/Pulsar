# Pulsar architecture

Start with the [system guide](docs/ARCHITECTURE.md) for the process graph,
boot sequence, media flow, audio ownership and shutdown. The host connects
over WebSocket and keeps native libraries inside the Pulsar process.

| Integration question | Owner and contract |
|---|---|
| Which scene is allowed on air? | [Orion admits the operator's intent](docs/architecture/switch-authority.md). |
| When did the image change? | [Pulsar commits the frame](docs/PROTOCOL.md#scene-switch-runtime-vendor-v1). Verify downstream pixels separately. |
| Which source owns the picture? | [Capture paths](docs/architecture/capture-paths.md) distinguish browser content, native effects and legacy replacement. |
| What changes between platforms? | [Patch stacks](docs/LIBOBS-CHANGES.md) and [Linux installation](docs/linux-port/INSTALL.md) document backend and packaging differences. |
| How can another process observe or coordinate a show? | [Trinity](docs/trinity/README.md) describes the local components and the remaining system-level work. |

Read the [decision records](docs/adr/ADR-INDEX.md) for rationale and the
[qualification backlog](docs/WORK-ITEMS.md) for unverified behavior.
