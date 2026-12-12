# Production cell

`pulsar-cell --journal NEW_FILE` consumes one private binary stream and
returns one Program response per tick. By default the cell flushes its
journal before replying. In the mapped pipeline, release only confirmed
frames as described below. The C++ worker combines
the [Concordia registry](../concordia/frames/README.md), [mixer](../mixer/README.md)
and [Continuum journal](../continuum/README.md). [Studio](../studio/README.md)
is the reference host. Use little-endian 64-bit systems and binary pipes.

## PCF5 input

Each packet begins with a little-endian uint32 byte count excluding the
prefix, capped at 128 MiB. ASCII lines use one space between fields and LF.
A complete payload consists of these records in order.

```text
PCF5 frame width height fps slots ring max_age_ms multiview
intent program preview mix key0 key1 gain0 gain1 gain2 gain3 gain4 gain5 gain6 gain7
name epoch sequence pts_ns pts_origin_ns show_origin_ns rate_num rate_den
<one BGRA image><one S16LE stereo block>
```

Repeat the descriptor and media pair for each slot. A dash alone replaces
an unchanged route, or a missing update after first registration. An
explicit gap is a descriptor prefixed by `gap ` without media. A gap
invalidates that sample when it reaches show time. A missing update may
repeat the last eligible picture within the age limit. Repeats never
replay PCM. Empty buses render black, dropped keys bypass and audio
becomes silent. Names are unique stable identifiers. Use 1–48 ASCII
letters, digits, dot, underscore or hyphen. Reserve `gap` and `-`.
Mapped Studio frames carry every descriptor and sequence equals show tick.

Frame indices start at zero without holes. Width is a multiple of 8 up to
4096 and height a multiple of 4 up to 2160. FPS divides 48000 and is at
most 120. Use 1–8 slots, ring depth 2–240, age 0–60000 ms and multiview
0 or 1. The raw ring budget is 512 MiB. Keep the entire format stable.
The input block contains width × height × 4 bytes, then 48000 / fps
stereo pairs of signed little-endian 16-bit samples. Clock mapping uses
the source origin and a rational scale to select the newest nonfuture
image. Use a strictly increasing nonnegative intent for each changed
route. The current canonical route may repeat verbatim. Absent channels
must have zero gain. All buses, keys and gains follow the mixer contract.

## Scanline transport

The optional, length-framed `PRIME5` request before tick zero initializes
the hash provider and echoes its payload. It is accepted only once and
creates no journal record. A PCF5R header uses the PCF5 fields. Every
inline picture is a validated [scanline plane](../scanlines/README.md).
The variant cannot change during a show. Clip references are excluded.
PCM, clocks, sparse updates and explicit gaps follow the usual rules.

A PGR5 response adds the payload byte count after the format fields
and marks the receipt with `rows=1`. Its payload holds a Program plane,
the ordinary PCM block and an optional multiview plane. The digests
commit to the encoded bytes including the bitmaps. These digests differ
from PCF5 and PGM5 even when the expanded pixels match. The integration
test compares both complete raw file outputs and the audio independently.

## Immutable video references

A `clip.` prefix followed by 64 lowercase SHA-256 hex digits and one
space before a descriptor replaces the inline image. Keep the PCM block.
The local `PULSAR_STUDIO_CLIPS` path supplies a concatenation of distinct
full-size BGRA images, at most 4,096 frames and 256 MiB. Each worker
checks the entire file on first access. A missing digest fails the show.
For direct restore, set this environment variable to the retained
`clips.bgra` before invoking the cell. The PCF5 input digest covers the
reference itself and inline audio. Use the same preload budget for a
file-based Studio rebuild.

`clips.inc` owns the verified catalog. `reuse.inc` bounds optional
render reuse by `PULSAR_STUDIO_REUSE_MIB`, default zero. The cell
always recomputes timing, PCM and the receipt. Only a byte-identical
audio block permits reuse of a cached media digest.

## PGM5 output and reconstruction

The same length framing encloses a PGM5 line with the frame and format,
one receipt line and the Program image, stereo block and optional BGRA
multiview. The receipt contains the route, format, tick, routing tally
masks, missing mask, input and output digests and each selected cursor.
The cursor fields are epoch, sequence, source time, show time, repeat
and skipped count. A selected gap has a leading gap field. The journal
is flushed before ordinary output. Wall time belongs to that execution only.

The optional mapped Studio pipeline extends the mapping descriptor with
the lead and show length. The cell replies with `PGQ5 through i format size`
instead of PGR5. The media at i is provisional. The guaranteed durable
index is max(-1, i − lead). Studio accepts only that exact value. During
checkpoint warmup the guarantee covers only the recovered segment and
Twin withholds admission until all pending replies match. After the last
mix, one framed `PGD5 i` request per remaining picture in order must be
echoed after its journal barrier. An early EOF is an error. Neither a
drain ticket nor a warmup probe adds a picture. See `commit.inc` for
the bounded writer and [Studio](../studio/README.md) for scheduling.
In pipelined mode the Windows mixing thread requests MMCSS Playback.
The journal thread retains ordinary scheduling.
A mapped ring can use up to 252 slots including two scratch slots and the
commit lead. The 1 GiB limit still applies. A resumed pipeline must start
at or before total minus lead so its journal covers every drain ticket.
Pipelined `--restore` loads a complete closed chain from frame zero.
Its event count must match the mapped show length before PRIME5 and before
a destination journal is created. Each reconstructed event must match before
submission to the normal bounded writer. `--resume-at` is mutually exclusive
with `--restore`. Retained PCF5R packets can also be replayed synchronously.

The input digest covers all descriptors and their media after the control
line. The output digest covers the concatenated raw output. Below 1 MiB
each uses SHA-256. At or above that threshold split the block at
floor(j × length / 4) for j from 0 to 4. SHA-256 each part, concatenate
the four lowercase hex strings in order and SHA-256 that ASCII result.
This allows parallel hashing. Digests detect disagreement and do not
authenticate the sender.

For a complete retained live show, use a binary-safe shell.
Choose a full worker journal beginning at frame zero under `workers/`. In cmd.exe,
choose fresh output names and check the process exit code.

```bat
pulsar-cell.exe --journal rebuilt.journal --restore workers/worker-1-1.journal < inputs.pcf > rebuilt.pgm
continuum_tool.exe verify rebuilt.journal
```

Restore loads and verifies a closed journal from frame zero, substitutes
the recorded routes and checks every reconstructed receipt before writing
it. A truncated, changed or extra packet fails the run. Discard partial
output after any error. Twin uses `--resume-at INDEX` for a different
operation, warming a replacement from a self-contained suffix. That
journal starts its own chain. An original full journal still matters.

Run `python -B trinity/cell/prove.py PATH_TO_BIN` to check two engines,
loss, warm replacement, live sockets, journal reconstruction, corruption,
audio, keys and Program bytes. Add `--bench 1920 1080 60 180` for a bounded
eight-source benchmark using looping files, a mirrored pair and multiview.
That timing excludes OBS, encoding, publication and display.
