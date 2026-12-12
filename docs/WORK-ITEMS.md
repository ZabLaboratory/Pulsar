# Engineering backlog

Use [qualification status](RESTE-A-FAIRE.md) for release and live checks.
The IDs below preserve the December review's references. They describe
engineering tasks and do not certify another repository's current state.

| ID | Owner and completion criterion |
|---|---|
| PUL-P0-1 | Prism packaging must match the selected release manifest, archive hash and executable version. Exercise the installed bytes. |
| PUL-P0-2 | Keep a reviewed secrets baseline. Distinguish generated evidence digests from credentials and audit new findings before changing exclusions. |
| PUL-P1-1 | Identify legacy capture consumers, test composed-scene migration and record a retirement decision. See [capture paths](architecture/capture-paths.md). |
| PUL-P1-2 | Exercise the [Orion authority boundary](architecture/switch-authority.md) through the host. A Preview-only intent must leave Program unchanged. |
| PUL-P1-3 | Publish reproducible Prepare/Take, CPU/GPU, dropped-frame and soak results per workload. Qualify optional transitions independently. |
| PUL-P1-4 | Reconcile the missing 3.0.1 and 3.0.2 changelog entries against their own release comparisons before reconstructing them. |
| PUL-P1-5 | Inventory by full filename and target. Repeat the check on every rebase because numeric prefixes can repeat. |
| PUL-P2-1 | Record upstream rebase frequency and owner. Replay each platform's ordered patches and repeat media, packaging and rollback tests. |
| PUL-P2-2 | Qualify Linux distribution and hardware separately from the Windows release. |
| PUL-P2-3 | Keep the [Preview audio and AFV decision](issue-252/preview-audio-afv-descope-v1.md) until an approved operator requirement changes it. |
| PUL-P2-4 | Reduce single-maintainer risk with reproducible builds, runbooks and a second maintainer who can perform release verification. |
