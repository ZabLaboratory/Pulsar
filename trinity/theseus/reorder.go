package main

// A future reference picture precedes the B pictures that fill the gap
// before it in presentation order. Once sent, that gap cannot be closed
// by a new IDR. Keep only the uncommitted end of the current decode chain.
const (
	maxTailFrames = 16
	maxTailMillis = 250
)

type pendingPicture struct {
	data     []byte
	dts, now int64
	replay   bool
}

type reorderTail struct {
	offset, horizon int64
	size            int
	pictures        []pendingPicture
}

// Replaying a complete reference chain maps each track by translation.
// Recover its original receipt times for the next correlation. Using
// the single replay instant as the receipt time for an entire GOP biases
// the audio and video medians differently when handoffs are close.
func (g *generation) translatedArrivals() (refs [2]history) {
	for i, track := range g.arrivals {
		base := g.target[i]
		if i == 0 {
			// A splice phase belongs to the output, not the source clock.
			base -= g.audioPhase
		}
		for _, s := range track {
			refs[i].push(base+delta(uint32(s.ts), g.origin), s.wall)
		}
	}
	return refs
}

// Carry sub-millisecond rounding between cuts at a steady cadence. The
// last interval alone can be 34 ms at every cut of a 30 Hz IPBB stream.
func (r *relay) cutStep(track history, discarded int, fallback int64) int64 {
	n := len(track) - discarded - 1
	if n < 3 {
		return fallback
	}
	for i := 1; i <= n; i++ {
		step := delta(uint32(track[i].ts), uint32(track[i-1].ts))
		if step < fallback-1 || step > fallback+1 {
			return fallback
		}
	}
	span := delta(uint32(track[n].ts), uint32(track[0].ts))
	const scale = 1_000_000
	duration := span*scale/int64(n) + r.cutRemainder
	step := (duration + scale/2) / scale
	r.cutRemainder = duration - step*scale
	return step
}

// Quantize the first fresh AAC packet to the nearest access-unit boundary.
// The adjustment is bounded by half a packet and never changes payloads.
func (r *relay) spliceAAC(g *generation, gap int64) int64 {
	ticks := (gap*r.rate + 512000) / 1024000
	g.audioPhase = (ticks*1024000+r.rate/2)/r.rate - gap
	g.target[0] += g.audioPhase
	g.snapAudio = false
	return g.audioPhase
}

func (r *relay) sendPicture(p pendingPicture) {
	sent := r.emit(video, p.dts, p.data)
	if !p.replay || p.dts == sent || len(r.refs[1]) == 0 {
		r.refs[1].push(sent, p.now)
	}
}

func (r *relay) flushTail() {
	for _, p := range r.tail.pictures {
		r.sendPicture(p)
	}
	r.tail = reorderTail{offset: r.tail.offset}
}

func (r *relay) picture(p pendingPicture, idr bool) {
	cts := compositionOffset(p.data)
	t := &r.tail
	if idr {
		// A normal GOP boundary on the same live encoder ends lookahead.
		r.flushTail()
		t.offset = cts
		r.key = p.data
		r.sendPicture(p)
		return
	}
	// With constant cadence a complete group has the same presentation
	// lead as the IDR, modulo millisecond quantization. Preserve every CTS
	// and send in decode order. Variable cadence and unusual streams must
	// never create unbounded buffering or stall an advancing publisher.
	horizon := p.dts + cts
	if len(t.pictures) > 0 {
		horizon = max(horizon, t.horizon)
	}
	if horizon <= p.dts+t.offset+2 || len(t.pictures) >= maxTailFrames ||
		t.size+len(p.data) > maxGOPBytes || horizon-p.dts-t.offset > maxTailMillis ||
		(len(t.pictures) > 0 && p.dts-t.pictures[0].dts >= maxTailMillis) {
		if len(t.pictures) > 0 {
			r.flushTail()
		}
		r.sendPicture(p)
		return
	}
	t.horizon = horizon
	t.size += len(p.data)
	t.pictures = append(t.pictures, p)
}
