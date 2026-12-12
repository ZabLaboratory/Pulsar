package main

import (
	"bytes"
	"fmt"
	"testing"
)

func TestDelayedLossReportUsesNextStandbyIDR(t *testing.T) {
	for _, ahead := range []int{1, 2, 7, 12} {
		h := setup(true)
		h.preserveCadence = true
		a, b := h.start(1, 0), h.start(2, 0)
		for i := 1; i <= 180+ahead; i++ {
			p := bytes.Clone(idr)
			p[len(p)-1] = byte(i)
			ts := uint32(i * 1000 / 60)
			if i <= 180 {
				h.feed(a, ts, p, int64(ts))
			}
			h.feed(b, ts, p, int64(ts)+2)
		}
		at := len(h.output)
		h.disconnect(a, 3250)
		out := h.output[at:]
		if len(out) != ahead {
			t.Fatalf("ahead %d, got %d pictures: %v", ahead, len(out), h.event)
		}
		for j, m := range out {
			if int(m.data[len(m.data)-1]) != 181+j {
				t.Fatal("skipped standby picture")
			}
		}
		if len(b.intra.packets) != 0 {
			t.Fatal("retained replay data after promotion")
		}
	}
}

func stampedPacket(tick int, show string) []byte {
	p := append(bytes.Clone(idr[:5]), 0, 0, 0, 52, 6, 5, 48)
	p = append(p, fmt.Sprintf("PulsarStudioTick%s%016x", show, tick)...)
	p = append(p, 128)
	p = append(p, idr[5:]...)
	p[len(p)-1] = byte(tick)
	return p
}

func TestStudioClockExactSuccessor(t *testing.T) {
	const show = "a000000000000044"
	for _, ahead := range []int{-10, -1, 0, 1, 6, 12} {
		h := setup(true)
		h.preserveCadence = true
		a, b := h.start(1, 0), h.start(2, 0)
		for i := 1; i <= 180+max(0, ahead); i++ {
			ts := uint32(i * 1000 / 60)
			if i <= 180 {
				h.feed(a, ts, stampedPacket(i, show), int64(ts))
			}
			if i <= 180+ahead {
				h.feed(b, ts, stampedPacket(i, show), int64(ts)+2)
			}
		}
		at := len(h.output)
		h.disconnect(a, 3200)
		if h.event["failover"]["alignment"] != "studio-tick" {
			t.Fatalf("offset %d: %+v", ahead, h.event)
		}
		for i := 181 + ahead; i <= 195; i++ {
			ts := uint32(i * 1000 / 60)
			h.feed(b, ts, stampedPacket(i, show), int64(ts)+250)
		}
		if len(h.output)-at != 15 {
			t.Fatalf("offset %d: %d pictures", ahead, len(h.output)-at)
		}
		for j, m := range h.output[at:] {
			if step := m.ts - h.output[at+j-1].ts; step < 16 || step > 17 {
				t.Fatalf("offset %d: unexpected successor interval %d", ahead, step)
			}
			if len(m.data) != len(idr) || int(m.data[len(m.data)-1]) != 181+j {
				t.Fatalf("offset %d: invalid successor at %d", ahead, j)
			}
		}
		if h.counts.studioGaps != 0 {
			t.Fatal("false gap on exact handoff")
		}
		h.feed(b, 3266, stampedPacket(195, show), 3600)
		if h.counts.studioGaps != 1 || h.event["studio_discontinuity"]["expected_tick"] != int64(196) {
			t.Fatal("undetected repeated tick")
		}
		h.feed(b, 3283, stampedPacket(212, show), 3617)
		if h.counts.studioGaps != 2 || h.event["studio_discontinuity"]["expected_tick"] != int64(196) {
			t.Fatal("whole-cycle gap or repeated notification")
		}
		if len(h.output) != at+17 {
			t.Fatal("stale active tag blocked output")
		}
	}
}

func TestStudioStampScope(t *testing.T) {
	p := stampedPacket(12, "a000000000000044")
	g := generation{contract: contract{avc: bytes.Clone(avc)}, gop: []message{{kind: video, data: p}}}
	if ok, _, _ := g.successor(studioStamp{"0000000000000000", 11}); ok {
		t.Fatal("aligned unrelated shows")
	}
	if ok, _, _ := g.successor(studioStamp{"a000000000000044", 24}); ok {
		t.Fatal("unbounded overlap")
	}
	g.avc[9] = 253
	if g.readStamp(p).show != "" {
		t.Fatal("stamp on two-byte NAL lengths")
	}
	g.avc[9] = 255
	p[60] = 0
	if g.readStamp(p).show != "" {
		t.Fatal("invalid SEI stop bit")
	}
}

func TestStudioWatchdogSuccessor(t *testing.T) {
	const show = "a000000000000044"
	for _, ahead := range []int{22, 24, 30} {
		h := setup(true)
		h.preserveCadence = true
		a, b := h.start(1, 0), h.start(2, 0)
		at := 0
		for i := 1; i <= 180+ahead; i++ {
			ts := uint32(i * 1000 / 60)
			if i <= 180 {
				h.feed(a, ts, stampedPacket(3742+i, show), int64(ts))
				if i%4 != 0 {
					h.feed(a, ts, sound, int64(ts))
				}
				at = len(h.output)
			}
			h.feed(b, ts, stampedPacket(3742+i, show), int64(ts))
			if i%4 != 0 {
				h.feed(b, ts, sound, int64(ts))
			}
		}
		h.tick(max(3400, int64((180+ahead)*1000/60)))
		if h.active != b || h.event["failover"]["alignment"] != "studio-tick" || h.counts.studioGaps != 0 {
			t.Fatal(ahead, h.event)
		}
		v, n := 0, 0
		var prev [2]uint32
		for _, pkt := range h.output[at:] {
			if pkt.ts <= prev[pkt.kind-audio] {
				t.Fatal("regressed timestamps")
			}
			prev[pkt.kind-audio] = pkt.ts
			if pkt.kind == audio {
				n++
				continue
			}
			if int(pkt.data[len(pkt.data)-1]) != (3923+v)%256 {
				t.Fatal("wrong picture", v)
			}
			v++
		}
		if v != ahead || n == 0 {
			t.Fatal(ahead, v, n)
		}
	}
}

func TestIntraWindowTrimsWholeAccessUnits(t *testing.T) {
	w := intraWindow{packets: []message{{kind: video, data: []byte{1}}, {kind: audio, data: []byte{2}}, {kind: video, data: []byte{3}}}, size: 3}
	w.trim(0, 250, maxGOPBytes-2, 1)
	if w.size != 1 || len(w.packets) != 1 || w.packets[0].data[0] != 3 {
		t.Fatal(w)
	}
}

func TestStudioRecoverAudioAtPictureCut(t *testing.T) {
	const show = "a000000000000044"
	for _, ahead := range []int{0, 1, 5, 10} {
		h := setup(true)
		h.preserveCadence = true
		a, b := h.start(1, 0), h.start(2, 0)
		for i := 1; i <= 180+ahead; i++ {
			ts := uint32(i * 1000 / 60)
			if i <= 180 {
				h.feed(a, ts, stampedPacket(i, show), int64(ts))
			}
			h.feed(b, ts, stampedPacket(i, show), int64(ts))
			switch i {
			case 179:
				h.feed(a, 2988, sound, 2988)
			case 180:
				h.feed(b, 3009, append(bytes.Clone(sound), 42), 3009)
			case 181:
				h.feed(b, 3030, append(bytes.Clone(sound), 43), 3030)
			}
		}
		last := h.last[0]
		at := len(h.output)
		h.disconnect(a, 3250)
		if ahead == 0 {
			h.feed(b, 3016, stampedPacket(181, show), 3251)
			h.feed(b, 3030, append(bytes.Clone(sound), 43), 3252)
		}
		var fresh []byte
		for _, p := range h.output[at:] {
			if p.kind != audio {
				continue
			}
			step := int64(p.ts) - last
			if step < 20 || step > 22 {
				t.Fatalf("step %d", step)
			}
			last = int64(p.ts)
			fresh = append(fresh, p.data[len(p.data)-1])
		}
		if !bytes.Equal(fresh, []byte{42, 43}) || h.event["failover"]["audio_from_previous_idr"] != true {
			t.Fatalf("ahead %d, samples %v, event %v", ahead, fresh, h.event)
		}
	}
}

func TestStudioAACBridgeBounds(t *testing.T) {
	const show = "a000000000000044"
	h := setup(true)
	h.lastStudio = studioStamp{show, 7}
	h.rate = 48000
	h.last[0] = 1000
	g := &generation{origin: 1033}
	g.avc = avc
	g.target[0] = 1033
	g.gop = []message{{kind: video, ts: 1033, data: stampedPacket(8, show)}}
	for _, test := range []struct {
		tick int
		id   string
		ts   uint32
		want bool
	}{
		{7, show, 1021, true}, {7, show, 1000, false}, {7, show, 1008, false}, {7, show, 1033, false},
		{7, "a000000000000045", 1021, false}, {3, show, 1021, false}, {8, show, 1021, false},
	} {
		g.intra.packets = []message{{kind: video, ts: 1016, data: stampedPacket(test.tick, test.id)}, {kind: audio, ts: test.ts, data: sound}}
		if _, ok := h.precedingAAC(g); ok != test.want {
			t.Fatalf("case %+v", test)
		}
	}
	g.intra.packets = []message{{kind: video, ts: 1016, data: stampedPacket(7, show)}, {kind: audio, ts: 1020, data: sound}}
	g.gop = append(g.gop, message{kind: audio, ts: 1022, data: sound})
	if _, ok := h.precedingAAC(g); ok {
		t.Fatal("overlap")
	}
	// The incoming audio can trail the video marker by 49 ms even
	// when it is the immediately preceding packet in decode order.
	g.gop = g.gop[:1]
	g.origin, g.target[0], g.gop[0].ts = 1070, 1070, 1070
	if _, ok := h.precedingAAC(g); !ok {
		t.Fatal("valid audio behind the picture clock")
	}
	g.origin, g.target[0], g.gop[0].ts = 1107, 1107, 1107
	if _, ok := h.precedingAAC(g); ok {
		t.Fatal("excessive lead")
	}
}

func TestStudioAudioBeforeOverlappingIDR(t *testing.T) {
	const show = "a000000000000044"
	for _, offset := range []int{0, 21} {
		h := setup(true)
		h.preserveCadence = true
		a, b := h.start(1, 0), h.start(2, 0)
		for i := 1; i <= 180; i++ {
			ts := uint32(i * 1000 / 60)
			h.feed(a, ts, stampedPacket(i, show), int64(ts))
			h.feed(b, ts, stampedPacket(i, show), int64(ts))
			if i == 178 {
				h.feed(a, uint32(2969+offset), sound, 2970)
			}
			if i == 179 {
				h.feed(b, 2990, append(bytes.Clone(sound), 42), 2990)
			}
		}
		at := len(h.output)
		last := h.last[0]
		h.disconnect(a, 3200)
		h.feed(b, 3011, append(bytes.Clone(sound), 43), 3201)
		h.feed(b, 3016, stampedPacket(181, show), 3202)
		var heard []byte
		pictures := 0
		for _, p := range h.output[at:] {
			if p.kind == video {
				pictures++
				if p.data[len(p.data)-1] != 181 {
					t.Fatal("duplicate picture")
				}
				continue
			}
			if gap := int64(p.ts) - last; gap < 20 || gap > 23 {
				t.Fatalf("offset %d gap %d", offset, gap)
			}
			last = int64(p.ts)
			heard = append(heard, p.data[len(p.data)-1])
		}
		if pictures != 1 || !bytes.Equal(heard, []byte{42, 43}[offset/21:]) {
			t.Fatal(offset, pictures, heard)
		}
	}
}

// A receiver saw 63552, two silence packets and 63616 across an IDR
// at 63634. Use the same relative timestamps and packet contents here.
func TestStudioTwoAudioUnitsBeforeCut(t *testing.T) {
	const show = "a000000000000044"
	for _, ahead := range []int{1, 5} {
		h := setup(true)
		h.preserveCadence = true
		a, b := h.start(1, 0), h.start(2, 0)
		for i := 1; i <= 180+ahead; i++ {
			ts := uint32(i * 1000 / 60)
			if i <= 180 {
				h.feed(a, ts, stampedPacket(i, show), int64(ts))
			}
			h.feed(b, ts, stampedPacket(i, show), int64(ts))
			switch i {
			case 178:
				h.feed(a, 2934, sound, int64(ts))
			case 179:
				h.feed(b, 2949, append(bytes.Clone(sound), 41), int64(ts))
			case 180:
				h.feed(b, 2970, append(bytes.Clone(sound), 42), int64(ts))
			case 181:
				h.feed(b, 2992, append(bytes.Clone(sound), 43), int64(ts))
			}
		}
		at, last, holes := len(h.output), h.last[0], h.counts.holeFrames
		h.disconnect(a, 3250)
		var fresh []byte
		for _, p := range h.output[at:] {
			if p.kind != audio {
				continue
			}
			if gap := int64(p.ts) - last; gap < 20 || gap > 23 {
				t.Fatal("audio gap", gap)
			}
			fresh = append(fresh, p.data[len(p.data)-1])
			last = int64(p.ts)
		}
		if !bytes.Equal(fresh, []byte{41, 42, 43}) || h.counts.holeFrames != holes {
			t.Fatalf("ahead %d samples %v, silence packets %d", ahead, fresh, h.counts.holeFrames-holes)
		}
	}
}
