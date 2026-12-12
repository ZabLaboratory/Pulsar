package main

import (
	"bytes"
	"slices"
	"testing"
)

func avcOffset(payload []byte, offset int64) []byte {
	v := bytes.Clone(payload)
	v[2], v[3], v[4] = byte(offset>>16), byte(offset>>8), byte(offset)
	return v
}

// Model 30 Hz decode order I P B B, with a 66 ms presentation lead.
// P is decoded before the two intervening B frames. An encoder killed
// after P or P B cannot deliver the missing frames.
func feedReordered(h *harness, g *generation, origin uint32, start int64, frames int) {
	h.feed(g, origin, avc, start)
	h.feed(g, origin, aac, start)
	audioTS := int64(45)
	for i := 0; i < frames; i++ {
		dts := int64(i * 100 / 3)
		for audioTS < dts {
			h.feed(g, origin+uint32(audioTS), sound, start+audioTS+3)
			audioTS += 21
		}
		if i == 0 {
			h.feed(g, origin, avcOffset(idr, 66), start)
			continue
		}
		display := i - 1
		if i%3 == 1 {
			display = i + 2
		}
		h.feed(g, origin+uint32(dts), avcOffset(predicted, 66+int64(display*100/3)-dts), start+dts)
	}
}

func TestReorderedCutsAndAudioLead(t *testing.T) {
	h := setup(true)
	active := &generation{id: 1}
	feedReordered(h, active, 0xfffffff0, 0, 47)
	for cycle := 0; cycle < 90; cycle++ {
		next := &generation{id: int64(cycle + 2)}
		start := int64(2000 * cycle)
		n := 46 + cycle%3
		feedReordered(h, next, 17000, start, n)
		discard := len(h.tail.pictures)
		h.disconnect(active, start+1600)
		event := h.event["failover"]
		if h.active != next || event["discarded_video_tail"] != discard || event["queued_video_replay"] != n-46 {
			t.Fatalf("cycle %d, wrong cut: %v", cycle, event)
		}
		if skew := next.target[0] - next.target[1]; skew < -11 || skew > 11 {
			t.Fatalf("cycle %d, A/V offset drifted to %d ms", cycle, skew)
		}
		active = next
	}
	var pts []int64
	var last [2]int64
	for _, m := range h.output {
		if m.data[1] == 0 {
			continue
		}
		i := m.kind - audio
		d := int64(m.ts)
		if last[i] != 0 {
			gap := d - last[i]
			if gap < 20 || gap > 43 || (m.kind == video && (gap < 33 || gap > 34)) {
				t.Fatalf("track %d at %d, DTS gap %d", i, d, gap)
			}
		}
		last[i] = d
		if m.kind == video {
			pts = append(pts, d+compositionOffset(m.data))
		}
	}
	slices.Sort(pts)
	if len(pts) != 91*46 {
		t.Fatalf("unexpected picture count %d", len(pts))
	}
	if drift := pts[len(pts)-1] - pts[0] - int64(len(pts)-1)*100/3; drift < -1 || drift > 1 {
		t.Fatalf("accumulated %d ms of presentation drift", drift)
	}
	for i := 1; i < len(pts); i++ {
		if gap := pts[i] - pts[i-1]; gap < 33 || gap > 34 {
			t.Fatalf("PTS gap %d at frame %d", gap, i)
		}
	}
}

func TestTailBoundsAndFillerIsolation(t *testing.T) {
	h := setup(true)
	g := h.start(1, 0)
	for i := 1; i <= 80; i++ {
		h.feed(g, uint32(i*5), avcOffset(predicted, 200), int64(i*5))
		if len(h.tail.pictures) > maxTailFrames {
			t.Fatal("lookahead escaped picture bound")
		}
	}
	if h.last[1] < 300 {
		t.Fatal("irregular composition timestamps blocked output")
	}
	h.tail.size = maxGOPBytes
	h.feed(g, 405, avcOffset(predicted, 200), 405)
	if len(h.tail.pictures) != 0 || h.last[1] != 405 {
		t.Fatal("lookahead escaped byte bound")
	}
	h.feed(g, 410, avcOffset(predicted, 200), 410)
	h.tick(810)
	if !h.filling || len(h.tail.pictures) != 0 || h.event["filler_started"]["discarded_video_tail"] != 1 {
		t.Fatal("incomplete chain survived watchdog")
	}
	h.feed(g, 900, idr, 900)
	if h.active != g || !bytes.Equal(h.output[len(h.output)-1].data, idr) {
		t.Fatal("recovery failed")
	}
}

func TestSpliceAACUsesOnlySourcePackets(t *testing.T) {
	for _, rate := range []int64{44100, 48000} {
		for gap := int64(1); gap <= 45; gap++ {
			h := setup(true)
			g := h.start(1, 0)
			h.rate = rate
			h.feed(g, 21, sound, 21)
			n := len(h.output)
			g.snapAudio = true
			h.feed(g, uint32(21+gap), sound, 21+gap)
			h.feed(g, uint32(21+gap+1024000/rate), sound, 45+gap)
			if len(h.output) <= n || len(h.output) > n+2 || h.counts.holeFrames != 0 || h.counts.silent != 0 {
				t.Fatalf("unexpected AAC count at %d Hz, %d ms", rate, gap)
			}
			if g.audioPhase < -12 || g.audioPhase > 12 || g.snapAudio {
				t.Fatalf("unbounded phase at %d Hz, %d ms: %d", rate, gap, g.audioPhase)
			}
			last := int64(21)
			for _, m := range h.output[n:] {
				d := int64(m.ts) - last
				if !bytes.Equal(m.data, sound) || d < 1024000/rate || d > 2*1024000/rate+1 {
					t.Fatalf("invalid AAC splice at %d Hz, %d ms: %d", rate, gap, d)
				}
				last = int64(m.ts)
			}
		}
	}
}

func TestOptionalCadenceForPredictiveAndIntra(t *testing.T) {
	o, err := parseOptions([]string{"--config-stdin", "--target", "rtmp://127.0.0.1:1936/live", "--strict-contract", "--preserve-cadence"})
	if err != nil || !o.strict || !o.preserveCadence {
		t.Fatalf("cadence option was not admitted: %v", err)
	}
	for _, intra := range []bool{false, true} {
		h := setup(true)
		h.relay = newRelay(o, h.send, h.events)
		active := h.start(1, 0)
		next := h.start(2, 0)
		for i := 1; i <= 30; i++ {
			ts := uint32(i * 100 / 3)
			h.feed(active, ts, predicted, int64(ts))
			picture := bytes.Clone(predicted)
			if intra {
				picture = bytes.Clone(idr)
			}
			picture[len(picture)-1] = byte(i)
			h.feed(next, ts, picture, int64(ts))
		}
		n := len(h.output)
		h.disconnect(active, 1001)
		want := 31
		if intra {
			want = 1
		}
		tail := h.output[n:]
		if len(tail) != want || tail[len(tail)-1].data[len(idr)-1] != 30 || h.event["failover"]["clamped_video_replay"] != 0 {
			t.Fatalf("intra=%v replayed wrong reference chain: %v", intra, h.event)
		}
		if h.output[2].ts != 1 || h.output[3].ts != 34 {
			t.Fatal("sequence headers shortened the first video interval")
		}
		last := uint32(1001)
		for _, m := range tail {
			if gap := m.ts - last; gap < 33 || gap > 34 {
				t.Fatalf("intra=%v video gap %d", intra, gap)
			}
			last = m.ts
		}
	}
}
