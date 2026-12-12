# Pulsar contributor guide

Start with the [handbook](docs/README.md), [release status](docs/STATUS.md) and [build instructions](docs/DEVELOPMENT.md). Use a dedicated checkout. The build replays patches inside the OBS submodule. Preserve unrelated work and keep each runtime in its own directory.

- Maintain the [process boundary](LICENSE-INVARIANTS.md). The host controls a separate child through authenticated loopback. Keep libobs, CEF and native modules outside the host address space.
- Follow the [switch contract](scripts/contracts/scene_switch_v1/README.md). A host admits a request. Pulsar commits the media change. Preserve the stable encoder attachment, shared [Program audio](docs/contracts/program-audio.md) and retry identity.
- Check [capture ownership](docs/architecture/capture-paths.md) before introducing sources or changing a graph. Reserve `SetCaptureSource` for managed replacement.
- Keep [Trinity](docs/trinity/README.md) usable by independent hosts. An identity provider or external controller belongs to deployment configuration.
- Update the [OBS inventory](docs/LIBOBS-CHANGES.md) with native patches. Update wire schemas, examples, component guides and affected tests together.
- Check local links and release references with `python scripts/handbook.py check`. Exercise examples separately. Run the tests relevant to the changed behavior. Report actual frame timing separately from functional results.
- Keep runtime passwords, publishing secrets and raw logs private. Use the launcher log callbacks for sanitized diagnostics.
