# Interactive replay of input orders

Continuum's interactive replay tool ships in both Pulsar 5.0.1 Windows
editions. It owns the input clock, verifies the sealed track, keeps the
original read-only and records a separate branch. The controller
owns the simulation and picture. It can supply both, supply simulation only,
or work with the orders offline. The handoff uses a separate
`continuum_tool` process and private standard streams. There is no new
network listener, native binding, account requirement or dependency on a UI.

Use this feature to ask what would happen with different **inputs**.
Keep engine observations, on-air receipts, retained media and the original
control log intact. A change to a scoreboard does not change car physics.
A replay requires controls, initial conditions, assets and the same simulation
rules. An MP4 alone cannot supply them.

See the [three Continuum data flows](../ARCHITECTURE.md#continuum-data-flows)
to choose between tracing an engine event, reconstructing a Studio mix
and changing an input. Start with the small example below or use the
[Vector Cup player in Orion](https://github.com/ZabLaboratory/Orion/tree/main/cmd/vector-cup)
for a 3D LSML scene.

## Try a decision at eight seconds

Build [Continuum](../../trinity/continuum/README.md#test-the-library-from-the-repository-root).
From the repository root on Windows run

```powershell
$tool = "build/continuum/Release/continuum_tool.exe"
python -B trinity/continuum/examples/race.py $tool --play
```

The [example controller](../../trinity/continuum/examples/race.py) uses
Python 3.10+ and Tk for the optional window. On a single-config build
pass the path to `build/continuum/continuum_tool`. The two lanes show a
synthetic race at 60 simulation ticks per second. Play past the decision,
toggle the boost and seek backwards. The green driver wins with the boost.
The red driver wins without it. The controller recomputes from the changed
order and displays both outcomes. This small CPU example illustrates the
protocol. It does not measure video cadence or run a production show.

Without `--play` the same program exports two PPM pictures, the input
journal and a variant. Use a fresh directory. In interactive mode the
saved variant reflects the choice at window close.

```powershell
python -B trinity/continuum/examples/race.py $tool --output build/race-example
```

## Bring a connector

Use `generic/1` for application-defined inputs. Choose `lsml-lsdp/1`
when a controller such as Orion must resolve an LSML scene and issue
LSDP transactions. These are replay profile names local to Continuum.
They do not change either external protocol. The tool does not discover
or start a connector. Without a matching declaration it answers `need`
and issues no simulation or render requests.

The [flat patch import example](../../trinity/continuum/examples/lsml_track.py)
accepts a matching scene and an ordered export with one patch per tick.

```powershell
python -B trinity/continuum/examples/lsml_track.py $tool scene.lsml mutations.json build/inputs.journal --fps 60
```

This adapter covers the integer-valued demo scene with ASCII keys and
flat bindings. It checks the scene fingerprint, order times, names, prior
hash links and sequence continuity. It does not verify the full tree or
authenticate the export. It stores the historical transaction ID for
correlation only. The profile basis commits to the scene version, initial
state hash, fps and adapter. For other scenes, use an LSML-aware importer
and pin all required external versions and resources.

The [Orion replay connector](https://github.com/ZabLaboratory/Orion/blob/main/docs/development/continuum-replay.md)
implements the profile for Vector Cup. It passes race state and inputs to
Blue 5, publishes the selected state to a private volatile LSDP receiver
and checks the resulting Solar/Vision composite. The introductory adapter
above remains a separate import example.

Use a private, isolated replay target for a connector. For
each step, restore the requested state, apply controls and recalculate any
dependent values. Allocate new transaction IDs, compute fresh before and
after hashes, and check acceptance before acknowledging the new state.
For rendering, resolve that state in the matching scene with retained
media at the requested time. Return the digest of the actual rendered
frame. Historical receipts are never permissions to publish. The tool
cannot prove what a remote viewer saw or verify a connector's claims.

## Record a sealed input track

`continuum_tool inputs-v1 NEW PROFILE BASIS` reads one row per order on
stdin. In all examples below columns are **TAB** separated, including
empty fields. End each line with LF. CRLF is accepted. Use compact UTF-8
text without literal control characters. Keep payloads at 1–8,192 bytes.
Percent escaping in the journal adds two bytes per percent sign and the
result must fit 15,872 bytes. A request line is limited to 16,384 bytes.
Use canonical nonnegative decimal integers up to 2^63−1. Use 64 lowercase
hexadecimal digits for every SHA-256 digest.

```text
MEDIA_NS    ORDER_ID    PAYLOAD
...
end         COUNT
```

Start at any nonnegative media time. Times never decrease. Equal times
preserve input order. IDs are unique, 1–128 characters from
`A-Z a-z 0-9 _ . : -`. The basis is a SHA-256 commitment to the initial
state and dependency set. The file is created exclusively after the input
checks pass. Require `recorded COUNT HEAD` and exit code zero. Store the
head externally. Only complete v2 input tracks with a terminal seal are
admitted. Neither a generic journal nor a recording of applied engine
events is accepted as an editable track.

## Start a session

`continuum_tool timeline-v1 BASE [--load PLAN] [--save NEW_PLAN]` opens
the completed track and optional variant read-only. Files are selected by
the launcher. Each process owns one editable view. Run multiple sessions
for independent variants. The first reply is

```text
ready   PROFILE    BASIS    BASE_HEAD    COUNT    FORK_OR_DASH    PLAN_HEAD_OR_DASH
```

Verify both heads against trusted values before serving data. Revision
starts at zero even after loading a plan. The revision is local to this
process. Positions are zero-based and stable across edits. Position 540
corresponds to order 541. Except during a connector callback, each command
below returns one reply line or `error CODE`. Only compare returns a block.

| Request | Reply and effect |
|---|---|
| `seek MEDIA_NS` | `at I` for the last order at or before that time. A time before the first order fails. |
| `fork I` | `forked REV I`. Allow edits starting at I. A loaded variant already has a fork. |
| `override REV I PAYLOAD` | `edited NEW_REV I`. Replace the entire input at I. |
| `inject REV I PAYLOAD` | Apply an extra input before the original at the same clock tick. Same reply as override. |
| `mute REV I` | Advance the tick without its input. Same reply. |
| `reset REV I` | Remove the edit at I. Same reply. |
| `compare I COUNT` | Return at most COUNT rows (1–512), followed by `end REV ROWS`. |
| `save REV` | `saved REV PLAN_HEAD`. Write the branch once to the new path provided at launch. |
| `connect PROFILE BASIS CAPABILITY` | `connected CAPABILITY`. Require the exact profile and basis. The same connector may upgrade simulation to rendering. |
| `resimulate REV VIEW I` | Compute through I inclusive, resuming from the valid prefix. |
| `render REV VIEW I` | Compute any missing states and request the image at I. |

Each position has at most one edit. A new edit replaces the old one.
A stale revision or edit before the fork is refused. Edits invalidate
only the variant's cached results from I onwards. The stored plan is a
sorted, sparse v2 journal with fork and seal records bound to the exact
parent head. It contains no rendered media or cached states. Reopen with
`--load` and a fresh `--save` destination for another durable version.

Compare never triggers rendering. Empty result fields mean uncomputed.
Preserve trailing empty columns. An absent input is the empty string.

```text
row   I   MEDIA_NS   ORDER_ID   INJECTED   EFFECTIVE   ORIGINAL   ACTION   ORIGINAL_STATE   ORIGINAL_FRAME   VARIANT_STATE   VARIANT_FRAME
```

## Drive simulation and rendering

The two views are `original` and `variant`. Capability `resimulate`
allows steps only. Capability `render` also allows drawing. A missing
capability returns `need PROFILE BASIS OPERATION`. Connect and repeat the
request. The tool never interprets the payload. A session is synchronous.
Reply to each callback before issuing another command.

```text
tool    step   TOKEN   VIEW   PREVIOUS   I   MEDIA_NS   ORDER_ID   INJECTED   EFFECTIVE
host    state  TOKEN   STATE_SHA256

tool    draw   TOKEN   VIEW   I   MEDIA_NS   STATE_SHA256
host    frame  TOKEN   FRAME_SHA256

tool    result REV     VIEW   I   STATE_SHA256   FRAME_SHA256_OR_EMPTY
```

Here `tool` and `host` show direction only. PREVIOUS is BASIS for the
first step, then the previous state digest. Store one restorable,
deterministic snapshot per returned digest. Keep these snapshots available
for the whole session, including after an edit. View labels must not affect
the outcome. The controller can reuse the original prefix before the fork.
A connector can answer `decline TOKEN REASON` instead of a receipt. The
request then fails, keeping only already confirmed work. A different
digest for a second rendering of a cached frame reports `render-diverged`.

End the session by closing stdin. Wrong reply types, invalid tokens,
truncated requests, invalid journals and file errors terminate the tool
with nonzero status. Apply host timeouts, retain private files, and check
the sealed file after a lost response. Never overwrite an existing
destination or use a partial file. Chain hashes detect corruption but do
not establish trusted provenance. Size the host for the complete track,
both result caches and its own snapshot store. No real-time deadline is
implied by the protocol.
