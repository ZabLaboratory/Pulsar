# Operating Pulsar

## A Take does not commit

Read `GetState` on the `pulsar-scene-switch` vendor. Match the intent and
command to the accepted preparation on the same lane. Check revisions and
typed errors. Reconcile `TakeCommitted`, frame ID and the role map before
acting on a lost reply. Preserve retry identity. Check the common Program
route for audio problems. Use the [canary guide](pulsar-dual-lane-canary.md)
and [latency probe](probe-take-latency.md) to isolate the failing boundary.

## The runtime will not start

Verify a private runtime directory and lease, protected WebSocket configuration,
an intact extracted tree and matching modules. Check readiness, authenticate
and inspect capabilities. Use redacted `onLog` or `onPrismLog` callbacks.
Compare the selected release manifest and hash with the installed archive
and `pulsar.exe --version`. Rerun the host integration against those bytes.
See [embedding](../PRISM-EMBEDDING.md), [ATL](atl-missing-build-failure.md)
and [offline probe failures](offline-probe-suite-connection-refused.md).

## Output or capture is wrong

- [Classify a failed start or disconnection](diagnose-a-failed-go-live.md).
- [Choose the correct capture path](../architecture/capture-paths.md).
  Check `GetInputKindList` before replacing managed scene items.
- Check [D3D11 returns](d3d11-return-transport.md), [DirectShow leases](directshow-lease-watcher.md)
  or [NVIDIA effect rollback](nv-filters-rollback.md).
- [Verify a release and propagate it to consumers](cut-a-release-and-propagate.md).
