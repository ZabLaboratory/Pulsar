# Host and runtime distribution policy

The [native runtime](LICENSE) is GPL-2.0-or-later. The [TypeScript client](packages/pulsar-client/LICENSE) and launchers have their own package licenses. The following rules define this project's engineering boundary. Review distribution obligations for the actual product and dependencies.

## Four invariants

1. **Run a separate process.** Launch the complete native distribution as a child. Keep the executable, matching libraries, plugins, assets and browser helpers together. Keep the runtime outside the Electron application archive.
2. **Control it over authenticated loopback.** Use the [WebSocket protocol](docs/PROTOCOL.md). Use OS facilities to start, supervise and terminate the child. Keep private engine transports, media mappings, named pipes and helper protocols internal. A DirectShow return is a video device interface.
3. **Keep the host independent of the native ABI.** Do not link or load libobs, Pulsar libraries or plugins into the consumer. Avoid native add-ons and generated bindings that expose these symbols. Add a versioned vendor request when an action is missing.
4. **Keep source ownership separate.** Do not copy native implementation files into a consumer. Use the public client, declared package interfaces and wire contracts. Distribute the matching source and notices required for the selected components.

## Review a host integration

- Inspect the dependency tree, build commands and installed application. Check the actual binary paths, loader configuration and child identity. Look for bundled native bindings and copied source as well as direct imports.
- Check that the host uses the [launcher lifecycle](docs/PRISM-EMBEDDING.md) and retains only necessary credentials. Recheck the packaged app, including shutdown, update and rollback.
- Record any proposed new interface, the files it distributes, who loads them and the applicable licenses before changing this boundary.

## Repository checks

| Check | Coverage |
| --- | --- |
| [Source isolation](scripts/check-license-isolation.sh) | Export macros, Node native bindings, build manifests and staging directories in the inspected paths |
| [Package audit](scripts/check-npm-pack-audit.sh) | Forbidden native source and build files in the package file lists |
| [Binary exports](scripts/check-binary-exports.ps1) | Export tables of the inspected Windows executables and allowed OBS module entry points |

These are scoped checks. A clean source scan cannot establish the contents of another application's installer or its legal compliance.
