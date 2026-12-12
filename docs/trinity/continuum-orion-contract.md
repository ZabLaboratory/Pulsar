# Intent and observation boundary

Use the `controller` emitter for external decisions. The POSIX writer
also accepts the historical `orion` role for compatibility. It accepts `intent`, `abort`
and `marker`. The engine reported `take`, `mutation`, `output_start`,
`output_end`, `discontinuity` and `marker`. ISO supplied markers and
discontinuities. Replay supplied markers only. Reject events outside
the emitter role. A shared bearer token alone does not establish role identity.

The prototype used newline-delimited JSON and acknowledged each event with
sequence and hash or an error. It limited identifiers to 128 bytes, payload
to 8,192 bytes and lines to 16 KiB. Explicit intent correlation is preferable
to the old oldest-pending match by source and output. The original 30-second
expiry used wall time. Media time estimates and regression clamps require
visible annotations. Check the [current integration](../../trinity/)
before using this historical wire design.

[Trinity design and scope](README.md) · [Local native implementation](../../trinity/)

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/trinity/continuum-orion-contract.md)
