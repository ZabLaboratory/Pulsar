# Scene hints from Solar

Send `pulsar:SetSceneHints` over authenticated loopback for Program only.
A change sequence can restart after resynchronization. Preserve a nondecreasing
unsigned `frame_id` across updates. A 250 ms heartbeat may reuse the ID
to keep a static hint inside the 500 ms freshness window.

Each hint contains 1–16 regions with integer `top`, `bottom`, `left` and
`right` and numeric `priority`. The optional `class` is `text`, `background`
or empty. The public vendor rejects priorities outside ±0.3 before the
internal validator can apply its wider guard. Clamp rectangles to the viewport, discard sides shorter than 16 pixels
and allow up to 15 changed regions at +0.1 plus a full background at −0.1.
Optional `cut` conveys a scene change. `complexity` estimates changed-area
fraction. Neither authorizes a Take.

Resolve changed nodes against the current composition projection. Verify
[validation](../../../../plugins/pulsar-frontend-stub/include/pulsar-scene-hints.h)
and observe applied, expired and rejected counts. A hint newer than the
committed frame may be ignored for that Take. Stop the sender and check
that expired hints clear.

[Original record at `ce1cbdb5`](https://github.com/ZabLaboratory/Pulsar/blob/ce1cbdb574fc7bb90f69f56f854375f590873554/docs/encoder-bench/phase3/roi-solar/SOLAR-EMITTER-INTERFACE.md)
