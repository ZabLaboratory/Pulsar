package main

import (
	"bytes"
	"strconv"
)

// Studio attaches a private user_data_unregistered SEI to each random
// access picture. The token scopes ticks to one show, never to an account.
type studioStamp struct {
	show string
	tick int64
}

func (c contract) readStamp(data []byte) studioStamp {
	if len(c.avc) < 10 || c.avc[9]&3 != 3 || len(data) < 66 || data[0] != 0x17 || data[1] != 1 || be.Uint32(data[5:9]) != 52 ||
		!bytes.Equal(data[9:28], []byte("\x06\x05\x30PulsarStudioTick")) || data[60] != 0x80 {
		return studioStamp{}
	}
	id := string(data[28:44])
	if _, err := strconv.ParseUint(id, 16, 64); err != nil {
		return studioStamp{}
	}
	n, err := strconv.ParseUint(string(data[44:60]), 16, 40)
	if err != nil {
		return studioStamp{}
	}
	return studioStamp{id, int64(n)}
}

// Prefer an exact successor. If the standby still holds the last emitted
// tick, don't replay it. Resume when a newer IDR arrives.
func (g *generation) successor(last studioStamp) (matched bool, rewind int, lag int64) {
	if last.show == "" {
		return
	}
	latest := g.readStamp(g.gop[0].data)
	if latest.show != last.show {
		return
	}
	for _, m := range g.gop[1:] {
		if m.kind == video {
			return
		}
	}
	if latest.tick <= last.tick+1 {
		lag = last.tick + 1 - latest.tick
		if lag > 12 {
			return false, 0, 0
		}
		return true, 0, lag
	}
	for i, m := range g.intra.packets {
		if m.kind != video {
			continue
		}
		stamp := g.readStamp(m.data)
		if stamp.show == last.show && stamp.tick == last.tick+1 {
			rewind = int(delta(g.origin, m.ts))
			g.gop = append(g.intra.packets[i:], g.gop...)
			g.origin = m.ts
			return true, rewind, 0
		}
	}
	return false, 0, 0
}

// An all-IDR standby can run several pictures ahead while the OS reports
// loss of the active socket. A stamped successor must still be available
// when the watchdog expires. Arrival estimates keep their shorter window.
type intraWindow struct {
	packets []message
	size    int
}

func (g *generation) nextIDR(ts uint32, remember bool, horizon int64) {
	if !remember || len(g.gop) == 0 || delta(ts, g.origin) > 100 || compositionOffset(g.gop[0].data) != 0 {
		g.reset()
	} else {
		for _, pkt := range g.gop[1:] {
			if pkt.kind == video {
				g.reset()
				break
			}
		}
		w := &g.intra
		w.packets = append(w.packets, g.gop...)
		w.size += g.size
		w.trim(ts, horizon, 0, 0)
		g.gop = nil
		g.size = 0
	}
	g.origin = ts
}

// Evict complete oldest pictures and their audio, rather than losing all
// usable successors when one new packet crosses a resource limit.
func (w *intraWindow) trim(ts uint32, horizon int64, extraBytes, extraPackets int) {
	for len(w.packets) > 0 && (w.packets[0].kind != video || delta(ts, w.packets[0].ts) > horizon ||
		w.size+extraBytes > maxGOPBytes || len(w.packets)+extraPackets > maxGOPPackets) {
		w.size -= len(w.packets[0].data)
		w.packets[0] = message{}
		w.packets = w.packets[1:]
	}
}

// The active clock and incoming wall-clock observations are independent.
// Choose the nearest available random access point to the next tick, never
// replay an earlier GOP from a predictive stream. This is an estimate, not
// a source frame number. Bound a rewind to the retained time horizon.
func (g *generation) bridgeIntra(prev *generation, target int64) int {
	w := &g.intra
	if len(w.packets) == 0 || len(prev.arrivals[1]) < 12 || len(g.arrivals[1]) < 12 {
		return 0
	}
	for _, pkt := range g.gop[1:] {
		if pkt.kind == video {
			return 0
		}
	}
	t, ok := aligned(prev.translatedArrivals()[1], g.arrivals[1], g.origin, 1000)
	if !ok || t <= target || t-target > 250 {
		return 0
	}
	distance, first := t-target, len(w.packets)
	for i, pkt := range w.packets {
		if pkt.kind != video {
			continue
		}
		d := t + delta(pkt.ts, g.origin) - target
		if d < 0 {
			d = -d
		}
		if d < distance {
			distance = d
			first = i
		}
	}
	if first == len(w.packets) {
		return 0
	}
	rewind := delta(g.origin, w.packets[first].ts)
	g.gop = append(w.packets[first:], g.gop...)
	g.origin = g.gop[0].ts
	return int(rewind)
}

// A video successor can begin up to two audio units late. Its predecessor
// may still own the real AAC sample at the next output boundary. Only
// use packets preceding the selected IDR in this same stamped show.
func (r *relay) precedingAAC(g *generation) (message, bool) {
	if len(g.gop) == 0 || r.rate <= 0 || r.lastStudio.show == "" {
		return message{}, false
	}
	var sample message
	same := false
	for _, p := range g.intra.packets {
		if p.kind == video {
			if p.ts == g.origin {
				break
			}
			stamp := g.readStamp(p.data)
			same = stamp.show == r.lastStudio.show && stamp.tick <= r.lastStudio.tick && r.lastStudio.tick-stamp.tick <= 2
			continue
		}
		if p.kind == audio && same {
			d := delta(p.ts, g.origin)
			gap := g.target[0] + d - r.last[0]
			// A later packet must not hide the first unoccupied slot.
			if d <= 0 && d*r.rate >= -4*1024000 && gap*r.rate >= 512000 && gap*r.rate < 1536000 {
				sample = p
				break
			}
		}
	}
	if len(sample.data) == 0 {
		return message{}, false
	}
	// The selected group may already provide this slot. Prefer that
	// group when it does, even if an earlier packet also rounds to it.
	for _, p := range g.gop {
		if p.kind == audio {
			if (g.target[0]+delta(p.ts, g.origin)-r.last[0])*r.rate < 1536000 {
				return message{}, false
			}
			break
		}
	}
	return sample, true
}
