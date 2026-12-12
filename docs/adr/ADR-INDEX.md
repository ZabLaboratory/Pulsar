# Architecture decision register

Dates, status and constraints belong to each recorded revision. An English
digest identifies its source revision. It cannot confer approval or replace
the original payload for signature or hash verification.

| Decision | Scope |
|---|---|
| [001](001-build-atl-gate-and-ci-compliance.md) | Windows ATL gate and CI checks |
| [002](002-m8-canvas-authored-live-test.md) | M8 canvas-authored live test and operator controls |
| [003](003-blue-driven-obs-scene-transition.md) | Historical Blue-driven transition design and amendments |
| [004](004-gpu-hardware-encoders.md) | Hardware encoder selection |
| [005](005-go-live-failure-diagnosability.md) | Output failure diagnosis, log controls and deployment preconditions |
| [Dual-lane core and Amendment 1](ADR-PULSAR-DUAL-LANE-001.md) | Stable views, atomic Cut, acceptance and RTMP measurement |
| [Amendment 2 reference](ADR-PULSAR-DUAL-LANE-001-Amendment-2-reference.md) | F02 return authority and exact payload identity |

Use [current switching authority](../architecture/switch-authority.md) for
integration. Record new decisions or dated amendments for any change of scope.
