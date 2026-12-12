package main

import "bytes"

const (
	maxGOPBytes   = 32 << 20
	maxGOPMillis  = 10000
	maxGOPPackets = 8192
)

type fields map[string]any
type generation struct {
	id      int64
	close   func()
	retired bool
	contract
	meta                 []byte
	intra                intraWindow
	gop                  []message
	size                 int
	arrivals             [2]history
	lastVideo, lastAudio int64
	lastDTS              uint32
	lastAudioDTS         uint32
	haveAudioDTS         bool
	origin               uint32
	target               [2]int64
	snapAudio            bool
	skipStale, resumeAt  int64
	audioPhase           int64
	commitID             string
	parent               int64
}

func (g *generation) reset() {
	g.intra = intraWindow{}
	g.gop = nil
	g.size = 0
}
func (g *generation) retire() {
	if g.retired {
		return
	}
	g.retired = true
	g.reset()
	if g.close != nil {
		g.close()
	}
}

type counters struct {
	handoffs, failovers, freeze, silent, holes, holeFrames int64
	studioGaps                                             int64
}

// The service loop is the sole owner of a relay, including ticks, media,
// disconnects and explicit handoffs. The only other egress writer sends
// protocol control packets under the wire's write lock.
type relay struct {
	lastStudio                                              studioStamp
	tail                                                    reorderTail
	cutRemainder                                            int64
	maxPTS, frameStep                                       int64
	reordered                                               bool
	strict, preserveCadence                                 bool
	watchdog, freezeInterval                                int64
	send                                                    func(message) error
	events                                                  func(string, fields)
	err                                                     error
	active, standby, recovering                             *generation
	current                                                 contract
	last                                                    [2]int64
	refs                                                    [2]history
	key                                                     []byte
	rate                                                    int64
	silence                                                 []byte
	filling                                                 bool
	fillWall, fillBase, nextFreeze, audioAnchor, audioCount int64
	counts                                                  counters
}

func newRelay(o options, send func(message) error, events func(string, fields)) *relay {
	return &relay{
		strict: o.strict, preserveCadence: o.preserveCadence,
		watchdog: o.watchdog, freezeInterval: o.freeze,
		send: send, events: events, last: [2]int64{-1, -1},
	}
}

func (r *relay) latest() int64 { return max(r.last[0], r.last[1]) }

// AVC carries a signed 24-bit PTS minus DTS in milliseconds.
func compositionOffset(p []byte) int64 {
	return int64(int8(p[2]))<<16 | int64(p[3])<<8 | int64(p[4])
}

func (r *relay) emit(kind byte, ts int64, p []byte) int64 {
	if r.err != nil {
		return ts
	}
	if kind == audio || kind == video {
		i := kind - audio
		ts = max(ts, r.last[i]+1)
		step := ts - r.last[i]
		r.last[i] = ts
		if kind == video && len(p) >= 5 && p[1] == 1 {
			if !r.filling && step > 1 && step <= 100 {
				r.frameStep = step
			}
			cts := compositionOffset(p)
			r.reordered = r.reordered || cts != 0
			r.maxPTS = max(r.maxPTS, ts+cts)
		}
	}
	if kind == video && r.preserveCadence && len(p) > 5 && p[1] == 1 {
		previous := r.lastStudio
		r.lastStudio = r.current.readStamp(p)
		if previous.show != "" && (previous.show != r.lastStudio.show || previous.tick+1 != r.lastStudio.tick) {
			r.counts.studioGaps++
			// Report once even for a permanently frozen input. The final
			// counter covers the full circuit and contains no show ID.
			if r.counts.studioGaps == 1 {
				r.events("studio_discontinuity", fields{"expected_tick": previous.tick + 1, "observed_tick": r.lastStudio.tick, "same_show": previous.show == r.lastStudio.show})
			}
		}
		if r.lastStudio.show != "" {
			// Remove the local SEI from the public contribution.
			clean := make([]byte, 0, len(p)-56)
			p = append(append(clean, p[:5]...), p[61:]...)
		}
	}
	r.err = r.send(message{kind: kind, ts: uint32(ts), data: p})
	return ts
}

func (r *relay) reject(g *generation, now int64) {
	r.events("generation_rejected", fields{"epoch": g.id})
	r.disconnect(g, now)
}

func (r *relay) disconnect(g *generation, now int64) {
	g.retire()
	if g == r.standby {
		r.standby = nil
	}
	if g == r.recovering {
		r.recovering = nil
	}
	if g == r.active {
		r.lost("active_disconnected", now)
	}
}

func (r *relay) header(g *generation, m message, now int64) {
	var old *[]byte
	if m.kind == video {
		if !validAVC(m.data) {
			r.reject(g, now)
			return
		}
		old = &g.avc
	} else {
		if rate, _ := aacFormat(m.data); rate == 0 {
			r.reject(g, now)
			return
		}
		old = &g.aac
	}
	if bytes.Equal(*old, m.data) {
		return
	}
	*old = m.data
	// An old GOP is never replayable under a modified decoder configuration.
	g.reset()
	g.arrivals = [2]history{}
	g.haveAudioDTS = false
	if g == r.standby {
		r.standby = nil
	}
	if r.strict && r.current.avc != nil && ((g.avc != nil && !bytes.Equal(g.avc, r.current.avc)) ||
		(g.aac != nil && !bytes.Equal(g.aac, r.current.aac))) {
		r.reject(g, now)
		return
	}
	if g == r.active {
		r.lost("contract_change", now)
	}
}

func (r *relay) media(g *generation, m message, now int64) {
	if g.retired {
		return
	}
	if m.kind == metadata {
		if len(m.data) > 1<<20 {
			return
		}
		if !r.control(g, m, now) {
			g.meta = publicMetadata(m.data)
		}
		return
	}
	p := m.data
	if len(p) < 2 || (m.kind == video && p[0]&15 != 7) || (m.kind == audio && p[0]>>4 != 10) {
		r.reject(g, now)
		return
	}
	if p[1] == 0 {
		if len(p) > 65536 {
			r.reject(g, now)
			return
		}
		r.header(g, m, now)
		return
	}
	if p[1] != 1 || g.avc == nil || g.aac == nil || len(p) < 3 {
		return
	}
	idr := false
	if m.kind == video {
		var picture bool
		picture, idr = avcPicture(p, g.avc)
		if !picture {
			return
		}
		if (g == r.active || len(g.gop) > 0) && delta(m.ts, g.lastDTS) <= 0 {
			return
		}
		g.lastDTS = m.ts
		g.lastVideo = now
	} else {
		// Duplicated or late packets must not keep a stalled audio clock alive.
		// Large resets are rebased by forward. delta handles RTMP wraparound.
		if g.haveAudioDTS {
			if d := delta(m.ts, g.lastAudioDTS); d <= 0 && d > -2000 {
				return
			}
		}
		g.lastAudioDTS, g.haveAudioDTS = m.ts, true
		g.lastAudio = now
	}
	g.arrivals[m.kind-audio].push(int64(m.ts), now)
	if g == r.active {
		// Keep the signed, wrapping RTMP time delta local to the current GOP.
		if idr {
			d := delta(m.ts, g.origin)
			g.target[0] += d
			g.target[1] += d
			g.origin = m.ts
		}
		r.forward(g, m, now, idr, false)
		return
	}
	if idr {
		remember := r.preserveCadence && g.commitID == "" && compositionOffset(p) == 0
		horizon := int64(250)
		if remember && g.readStamp(p).show != "" {
			horizon = min(int64(maxGOPMillis), r.watchdog+250)
		}
		g.nextIDR(m.ts, remember, horizon)
	} else if len(g.gop) == 0 {
		return
	}
	d := delta(m.ts, g.origin)
	if m.kind == audio && (d < -maxGOPMillis || d > maxGOPMillis) {
		return
	}
	g.intra.trim(g.origin, maxGOPMillis, g.size+len(p), len(g.gop)+1)
	if d > maxGOPMillis || g.size+len(p) > maxGOPBytes || len(g.gop) >= maxGOPPackets {
		g.reset()
		if r.standby == g {
			r.standby = nil
		}
		return
	}
	g.gop = append(g.gop, m)
	g.size += len(p)
	if !idr {
		return
	}
	if g.commitID != "" {
		// A planned transition cannot displace automatic redundancy or
		// go on air if its parent dies before the explicit commit.
		if r.active == nil || r.active.id != g.parent {
			g.retire()
			return
		}
		r.events("generation_ready", fields{"epoch": g.id, "parent": g.parent, "contract": g.hash()})
		return
	}
	if r.active == nil {
		r.promote(g, nil, "first_idr", now)
	} else if r.standby != g {
		// A partial or older candidate cannot evict a ready generation.
		if r.standby != nil {
			if r.standby.id > g.id {
				g.retire()
				return
			}
			r.standby.retire()
		}
		r.standby = g
		r.events("standby_ready", fields{"epoch": g.id, "contract": g.hash()})
	}
}

// Optional private AMF0 data messages, scoped to this authenticated socket.
// An ordinary encoder only needs to publish media for automatic failover.
func (r *relay) control(g *generation, m message, now int64) bool {
	vals, err := commandValues(m)
	if err != nil || vals[0] != "onTheseus" {
		return false
	}
	cmd, _ := vals[1].(object)
	action, _ := cmd["action"].(string)
	id, _ := cmd["commit_id"].(string)
	if id == "" || len(id) > 128 || g == r.active {
		return true
	}
	switch action {
	case "prepare":
		parent, ok := cmd["parent"].(float64)
		if !ok || r.active == nil || float64(r.active.id) != parent || g.commitID != "" || len(g.gop) != 0 {
			return true
		}
		g.commitID = id
		g.parent = r.active.id
		r.events("generation_prepared", fields{"epoch": g.id, "parent": g.parent})
	case "abort":
		if id == g.commitID {
			r.disconnect(g, now)
			r.events("generation_aborted", fields{"epoch": g.id})
		}
	case "commit":
		if id == g.commitID && r.active != nil && r.active.id == g.parent && r.ready(g, now) {
			r.promote(g, r.active, "commit", now)
		}
	}
	return true
}

func (r *relay) ready(g *generation, now int64) bool {
	return g != nil && !g.retired && len(g.gop) > 0 && now-g.lastVideo < r.watchdog &&
		(!r.strict || g.contract.equal(r.current))
}

func (r *relay) lost(reason string, now int64) {
	prev := r.active
	if r.ready(r.standby, now) {
		r.promote(r.standby, prev, reason, now)
		return
	}
	if r.standby != nil {
		r.standby.reset()
		r.standby = nil
	}
	r.active = nil
	discarded := len(r.tail.pictures)
	r.tail = reorderTail{}
	if !prev.retired {
		// The stalled producer can recover at its next IDR until another
		// producer takes over. Never resume on a predicted frame after freeze.
		prev.reset()
		prev.arrivals = [2]history{}
		r.recovering = prev
	}
	r.filling = true
	r.fillWall, r.fillBase = now, r.latest()
	r.nextFreeze = r.last[1] + r.freezeInterval
	r.events("filler_started", fields{"reason": reason, "epoch": prev.id, "discarded_video_tail": discarded})
}

func (r *relay) promote(g, prev *generation, reason string, now int64) {
	if g.retired || len(g.gop) == 0 || (r.strict && r.current.avc != nil && !g.contract.equal(r.current)) {
		r.reject(g, now)
		return
	}
	first := r.current.avc == nil
	changed := !first && !g.contract.equal(r.current)
	discarded := len(r.tail.pictures)
	r.tail = reorderTail{}
	target := int64(0)
	step := r.frameStep
	if step < 5 {
		step = 33
	}
	cts := compositionOffset(g.gop[0].data)
	reordered := r.reordered || cts != 0
	splice := (reordered || r.preserveCadence) && prev != nil && !changed
	g.snapAudio = splice
	g.audioPhase = 0
	if splice {
		step = r.cutStep(prev.arrivals[1], discarded, step)
	} else {
		r.cutRemainder = 0
	}
	if !first {
		// Anchor the replacement IDR to the video cadence. Anchoring to
		// the last audio packet adds its lead on every reconnect.
		target = max(r.last[1]+step, r.last[0]+1)
	}
	var matched bool
	var lag int64
	rewind := 0
	if splice && !reordered && r.preserveCadence {
		matched, rewind, lag = g.successor(r.lastStudio)
		if !matched {
			rewind = g.bridgeIntra(prev, r.last[1]+step)
		}
	}
	old := r.last
	mode := "legacy-replay"
	g.target = [2]int64{target, target}
	if prev != nil && !changed {
		refs := r.refs
		if splice {
			refs = prev.translatedArrivals()
		}
		if t, ok := aligned(refs[1], g.arrivals[1], g.origin, 1000); ok && t >= r.latest()-maxGOPMillis && t <= target+2000 {
			mode = "frame-accurate"
			anchor := t
			if t > target {
				t = target
				if !splice {
					anchor = t
				}
				mode = "frame-accurate-clamped"
			}
			g.target = [2]int64{t, t}
			if a, ok := aligned(refs[0], g.arrivals[0], g.origin, 2000); ok && a >= anchor-maxGOPMillis && a <= anchor+maxGOPMillis {
				g.target[0] = t + (a - anchor)
			}
		}
	}
	// Clamping each old DTS to a 1 ms step changes presentation order
	// when B frames carry offsets. Translate both tracks as a unit and
	// keep the new IDR strictly beyond the previous presentation horizon.
	shift := int64(0)
	if !first && (reordered || splice) {
		firstDTS := max(r.last[1]+1, r.maxPTS+step-cts)
		shift = max(0, firstDTS-g.target[1])
		if splice {
			// AAC may already cover the discarded tail. Splice on the
			// video horizon and suppress overlapping audio in forward.
			shift = firstDTS - g.target[1]
			// Millisecond-scale arrival jitter must not accumulate as a
			// new A/V offset every time we replay a compatible GOP.
			if skew := g.target[0] - g.target[1]; skew > -1024000/r.rate && skew < 1024000/r.rate {
				g.target[0] = g.target[1]
			}
		}
		g.target[0] += shift
		g.target[1] += shift
	}
	if prev != nil {
		prev.retire()
	}
	if r.recovering != nil && r.recovering != g {
		r.recovering.retire()
	}
	r.recovering = nil
	r.active = g
	if g == r.standby {
		r.standby = nil
	}
	g.commitID = ""
	if mode == "legacy-replay" {
		r.refs = [2]history{}
	}
	if first && len(g.meta) > 0 {
		r.emit(metadata, 0, g.meta)
	}
	if first || changed {
		r.current = g.contract
		r.rate, r.silence = aacFormat(g.aac)
		r.emit(video, target, g.avc)
		r.emit(audio, target, g.aac)
		r.audioAnchor, r.audioCount = r.last[0], 0
		if first && (reordered || r.preserveCadence) {
			// Headers occupy timestamp zero. Move both tracks together
			// instead of shortening the first interval by clamping only the IDR.
			g.target = [2]int64{target + 1, target + 1}
		}
	}
	g.skipStale, g.resumeAt = 0, 0
	if matched {
		// Video and PCM belong to the same Studio show. Do not introduce
		// a new skew based on the OS notification time of a dead peer.
		g.target[1] = r.last[1] + step - lag*step
		g.target[0] = g.target[1]
		mode = "studio-tick"
		if lag > 0 {
			g.skipStale = lag - 1
			g.resumeAt = r.last[1] + step
		}
	}
	event := fields{"epoch": g.id, "contract": g.hash(), "contract_change": changed, "after_filler": r.filling, "egress_target_ts": g.target[1]}
	r.filling = false
	var dropped, clamped, replayed int
	if matched && lag <= 1 {
		// Recheck the next slot after the first packet fixes the phase.
		// Never fill the overlap with unrelated or synthesized samples.
		for recovered := 0; recovered < 2; recovered++ {
			m, ok := r.precedingAAC(g)
			if !ok {
				break
			}
			r.forward(g, m, now, false, true)
			if recovered == 0 {
				event["audio_gap_ms"] = r.last[0] - old[0]
			}
			event["audio_from_previous_idr"] = true
			replayed++
		}
	}
	if matched && lag > 0 {
		// With one tick of overlap the held IDR is already on air,
		// but it can carry the next unplayed audio unit. Do not lose
		// that packet when suppressing the duplicate video.
		if lag == 1 {
			for _, m := range g.gop[1:] {
				if m.kind != audio {
					continue
				}
				gap := g.target[0] + delta(m.ts, g.origin) - r.last[0]
				if gap*r.rate < 512000 || gap*r.rate >= 1536000 {
					continue
				}
				r.forward(g, m, now, false, true)
				if _, reported := event["audio_gap_ms"]; !reported {
					event["audio_gap_ms"] = r.last[0] - old[0]
				}
				event["audio_from_previous_idr"] = true
				replayed++
				break
			}
		}
		g.gop = nil
	}
	if replayed > 0 {
		event["recovered_audio_units"] = replayed
	}
	for i, m := range g.gop {
		before := r.last[m.kind-audio]
		if m.kind == video && g.target[1]+delta(m.ts, g.origin) <= before {
			clamped++
		}
		r.forward(g, m, now, i == 0, true)
		after := r.last[m.kind-audio]
		if before == after && m.kind == audio {
			dropped++
			continue
		}
		replayed++
		if m.kind == audio && before == old[0] {
			event["audio_gap_ms"] = after - before
		}
		if i == 0 {
			event["video_gap_ms"] = after - old[1]
		}
	}
	g.reset()
	r.counts.handoffs++
	if prev != nil {
		r.counts.failovers++
		event["previous_epoch"] = prev.id
		event["reason"] = reason
		event["alignment"] = mode
		event["cadence_splice"] = splice
		event["intra_rewind_ms"] = rewind
		event["standby_lag_frames"] = lag
		event["audio_shift_ms"] = g.target[0] - g.target[1]
		event["audio_phase_ms"] = g.audioPhase
		event["presentation_shift_ms"] = shift
		event["timeline_shift_ms"] = g.target[1] - target
		event["dropped_audio_replay"] = dropped
		event["clamped_video_replay"] = clamped
		event["discarded_video_tail"] = discarded
		event["queued_video_replay"] = len(r.tail.pictures)
		event["replayed_packets"] = replayed - len(r.tail.pictures)
		r.events("failover", event)
	} else {
		r.events("generation_committed", event)
	}
}

func (r *relay) forward(g *generation, m message, now int64, idr, replay bool) {
	i := m.kind - audio
	out := g.target[i] + delta(m.ts, g.origin)
	if m.kind == video {
		// Skip only the known overlap on promotion. A bad or frozen tag
		// on an active contribution must never silence the output.
		if g.skipStale > 0 {
			g.skipStale--
			if current := g.readStamp(m.data); idr && current.show == r.lastStudio.show && current.tick <= r.lastStudio.tick {
				return
			}
			g.skipStale = 0
		}
		if g.resumeAt != 0 {
			// Several quantized 16/17 ms intervals need not add up to
			// lag times the last rounded step. Anchor the first successor once.
			if current := g.readStamp(m.data); idr && current.show == r.lastStudio.show && current.tick == r.lastStudio.tick+1 {
				g.target[1] += g.resumeAt - out
				out = g.resumeAt
			}
			g.resumeAt = 0
		}
		r.picture(pendingPicture{m.data, out, now, replay}, idr)
		return
	}
	if !replay && (out < r.last[0]-2000 || out > r.last[0]+maxGOPMillis) {
		g.target[0] += r.last[0] + 21 - out
		out = r.last[0] + 21
	}
	if out <= r.last[0] {
		return
	}
	gap := out - r.last[0]
	if g.snapAudio && gap <= maxGOPMillis {
		out += r.spliceAAC(g, gap)
		if out <= r.last[0] {
			return
		}
	}
	if gap > 45 && gap <= maxGOPMillis {
		r.counts.holes++
		r.fillAudio(out-11, false)
	}
	sent := r.emit(audio, out, m.data)
	r.audioAnchor, r.audioCount = sent, 0
	r.refs[0].push(sent, now)
}

// Compute each timestamp from an anchor to avoid accumulating rounded
// 21/23 ms increments. Bound work per tick even after a suspended process.
func (r *relay) fillAudio(limit int64, filler bool) {
	for range 512 {
		next := r.audioAnchor + ((r.audioCount+1)*1024000+r.rate/2)/r.rate
		if next > limit || r.err != nil {
			return
		}
		r.emit(audio, next, r.silence)
		r.audioCount++
		if filler {
			r.counts.silent++
		} else {
			r.counts.holeFrames++
		}
	}
}

func (r *relay) tick(now int64) {
	if g := r.active; g != nil {
		if now-g.lastVideo >= r.watchdog {
			r.lost("video_stalled", now)
		} else if now-g.lastAudio >= 100 && r.last[1]-r.last[0] >= 66 {
			// Cover missing AAC while real video is still progressing. Leave
			// one packet of headroom for jitter and never lead the video.
			r.fillAudio(min(r.last[1]-23, r.audioAnchor+now-g.lastAudio), false)
		}
	}
	if r.filling {
		limit := r.fillBase + now - r.fillWall
		r.fillAudio(limit, true)
		if r.nextFreeze <= limit {
			r.emit(video, r.nextFreeze, r.key)
			r.nextFreeze += r.freezeInterval
			r.counts.freeze++
		}
	}
}
