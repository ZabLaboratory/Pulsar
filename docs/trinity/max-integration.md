# Trinity MAX integration (2026-12-11)

**Status 2026-12-12: merged into main (`ef2f3a08`), nothing enabled
by default, Continuum plugin inert without env. Scores: Concordia
15/20, Theseus 16/20, Continuum 15.5/20.**
Integration branch `Anaïs-Recherche-trinite-max-integration`, based on
the trinity integration base `13291b07`, merging (merge commits, no
squash, zero conflicts):

1. `Anaïs-Recherche-trinite-max-egress` (`92e6f46`) — Concordia
   multi-client egress on one shared playout clock + Theseus
   frame-accurate failover. Audio failover gap 782 ms → 2–22 ms.
   See `max-egress-frameaccurate.md`.
2. `Anaïs-Recherche-trinite-max-ptp2110` (`0f4985e`) — software PTP
   slave/grandmaster + ST 2110-20 (RFC 4175) sender/receiver, proven
   in VPS netns. See `concordia-ptp2110-soft.md`.
3. `Anaïs-Recherche-trinite-max-ndi` (`be0c7cd`) — NDI sender/receiver
   backend via operator-installed runtime (dlopen), licence gate
   documented, real NDI not yet exercised. See `concordia-ndi.md`.

Plus one security-hardening commit (review of the new paths):
bounded ST 2110 frame assemblies + interval-coverage completeness +
SSRC filter, PTP parse bounds / Delay_Req rate limit / absurd-offset
rejection, NDI absolute dlopen path + frame-geometry validation +
exact source-name match, Theseus redirect refusal on the stream-key
fetch + bounded pre-auth ingest connections, Concordia egress
client/latency bookkeeping bounds.

Companion branches in their own repos (no cross-repo merge):
ZabAuth `Anaïs-Recherche-zabauth-streamkey` (`f3cc72d`, stream-key
custody endpoint, validated against real ZabGate) and Orion
`Anaïs-Recherche-orion-continuum-emitter` (`47f37ba`, intent emitter,
inert without env, rebase on current Orion main before merge).

## Proof on the integrated tree (VM, 2026-12-11)

- Concordia 52/52, Theseus 29/29, Continuum CTest 1/1.
- Combined soak, 320×180 (VM capacity; 640×360 degrades on 1.5 shared
  CPU): 1 852 s publication, 8× kill -9 of the active engine with
  replacement standby on the same Concordia egress, 3× 5 s source
  cuts (sender SIGSTOP), 1 platform session, max gaps video 34 ms /
  audio 22 ms, all 8 failovers frame-accurate (audio gaps 2–22 ms),
  silence filler 0 frames, mean_volume −24.5 dB (real content),
  Concordia audit `unexplained_holes=0`, Continuum journal 31 events
  chain-verified, no stream key in logs. 15/15 checks.
- Pulsar Linux CTest: 13/14 raw in this VM; the one failure
  (`program-present-linux-probe`) is the test's ENVIRONMENT property
  overwriting `LD_LIBRARY_PATH` and losing the syslibs
  (`libavcodec.so.60` not found). Same binary/args under Xvfb with
  both lib paths: PASS ×2 at 59.7/60.0 fps llvmpipe. No trinity diff
  touches the root build.

## Remaining (not VM code)

NDI licence acceptance (licensee), broadcast hardware (PTP NIC,
ST 2059-2 grandmaster, 2022-7/NMOS/-30/-40), GPU/PC re-proof at
640×360+, Windows/MSVC + Orion named pipe, ZabAuth merge/deploy +
KEK, Theseus service-token refresh (≤ 1 h), Orion rebase/merge,
real RTMPS platform. Full synthesis with the merge recommendation:
`TRINITE-MAX-SYNTHESE-2026-12-11.md` in the workspace reports.
