# Install and update Pulsar

The [Windows 5.0.1 release](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.1) contains six files. Choose a runtime ZIP. For a Node host, also download the client and the matching launcher. Use the manifest to pin Full in Prism.

## Windows runtimes

| Download | Bytes | Contents and limits |
| --- | ---: | --- |
| [Full ZIP](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/pulsar-windows-x64-full-v5.0.1.zip) | 187,932,565 | Engine, Trinity, CEF runtime, browser sources, text, VLC and NVIDIA filter module. Device drivers and optional SDKs are separate. |
| [Light ZIP](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/pulsar-windows-x64-v5.0.1.zip) | 59,508,991 | Engine and Trinity. Two browser helper files are present but the CEF libraries and resources are absent. Choose Full for web pages. |
| [Runtime manifest](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/prism-pulsar-runtime-manifest.json) | 401 | `prism.component.release.v1` with the Full archive name, URL, release tag, version and SHA-256. |

Both editions include `bin/64bit/continuum_tool.exe` with `inputs-v1` and `timeline-v1`.
See [interactive replay](trinity/continuum-replay.md) for the controller contract. The previous
[5.0.0 archives](https://github.com/ZabLaboratory/Pulsar/releases/tag/v5.0.0) remain available for rollback and lack these commands.

## Host packages

Install the two matching tarballs together. Version 5.0.1 is distributed through GitHub. An unversioned install from npm can select a different release.

| Download | Role |
| --- | --- |
| [Client](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/clodocapeo-pulsar-client-5.0.1.tgz) | [Typed WebSocket client](../packages/pulsar-client/README.md) for either edition |
| [Full launcher](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/clodocapeo-pulsar-bundle-full-5.0.1.tgz) | [Full process wrapper](../packages/pulsar-bundle-full/README.md) for hosts using CEF |
| [Light launcher](https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/clodocapeo-pulsar-bundle-5.0.1.tgz) | [Light process wrapper](../packages/pulsar-bundle/README.md) for hosts using the smaller runtime |

## Verify a download

Save [SHA256SUMS](SHA256SUMS) as plain text alongside the assets. The following PowerShell example checks the four files needed for an integrated Full installation. For Light, select the Light ZIP, Light launcher and the same client. Omit the Full manifest.

```powershell
$ErrorActionPreference = 'Stop'
$files = @(
    'pulsar-windows-x64-full-v5.0.1.zip',
    'prism-pulsar-runtime-manifest.json',
    'clodocapeo-pulsar-client-5.0.1.tgz',
    'clodocapeo-pulsar-bundle-full-5.0.1.tgz'
)
$expected = @{}
foreach ($line in Get-Content -LiteralPath './SHA256SUMS') {
    if ($line -notmatch '^([a-f0-9]{64})  ([a-z0-9.-]+)$') { throw 'Malformed checksum entry' }
    if ($expected.ContainsKey($Matches[2])) { throw 'Duplicate checksum entry' }
    $expected[$Matches[2]] = $Matches[1]
}
foreach ($file in $files) {
    $actual = (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash
    if ($actual -ne $expected[$file]) { throw "Checksum mismatch for $file" }
    Write-Output "Verified $file"
}
```

For Full, check the manifest against the approved archive as well.

```powershell
$m = Get-Content -LiteralPath './prism-pulsar-runtime-manifest.json' -Raw | ConvertFrom-Json
$name = 'pulsar-windows-x64-full-v5.0.1.zip'
if ($m.schema_version -ne 'prism.component.release.v1' -or
    $m.component -ne 'pulsar' -or $m.version -ne '5.0.1' -or
    $m.release_tag -ne 'v5.0.1' -or $m.artifact_name -ne $name -or
    $m.artifact_url -ne "https://github.com/ZabLaboratory/Pulsar/releases/download/v5.0.1/$name" -or
    $m.artifact_sha256 -ne "sha256:$($expected[$name])") {
    throw 'Runtime manifest mismatch'
}
```

## Install or roll back

1. Preserve the active runtime, host lockfile, compatible settings and a working fallback. Extract the new archive beside the old installation. Keep `bin/64bit`, `obs-plugins/64bit` and `data` together. Never copy individual DLLs across versions.
2. [Check the version](../README.md#check-the-runtime). For a Node host, [install the tarballs and select the extracted directory](PRISM-EMBEDDING.md#stage-a-matching-release). Keep binaries outside the application archive.
3. Start a child with its own runtime directory. Use the port and credentials it reports. Read the actual loopback port from the private `PULSAR_READY` line. Authenticate and run the [preflight](OPERATIONS.md#before-the-show).
4. On failure, stop the new outputs, wait for the recording to finalize and shut down the child. Restore the previous directory, dependencies and settings as a unit. Retain the failed run privately. Do not have an older process append to the new journal.

A host update is a separate operation. Recheck the installed binary and output after packaging.
