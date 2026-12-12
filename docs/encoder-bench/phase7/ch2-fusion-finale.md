# Combined GOP, IDR and ROI changes

The combined frontend keeps the configured GOP on x264 fallback and
calls a single IDR dispatcher. The multi-stream vendor submits scene hints
to the frontend validator. The former standalone patch62 hook would cause
duplicate requests and must stay out of the integrated build.

Check normal and fallback startup, all three IDR modes, a stale hint,
one active sender and rollback to defaults. See the [Linux rebase](../REBASE-LINUX-2026-12-11.md)
and [measurement summary](../SYNTHESE-OBJECTIF-2.md).

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase7/ch2-fusion-finale.md)
