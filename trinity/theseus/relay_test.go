package main

import (
	"bytes"
	"strings"
	"testing"
)

var (
	avc       = []byte{0x17, 0, 0, 0, 0, 1, 100, 0, 31, 255, 225, 0, 2, 0x67, 1, 1, 0, 2, 0x68, 1}
	aac       = []byte{0xaf, 0, 0x11, 0x90}
	idr       = []byte{0x17, 1, 0, 0, 0, 0, 0, 0, 3, 0x65, 0x88, 0x84}
	predicted = []byte{0x27, 1, 0, 0, 0, 0, 0, 0, 3, 0x41, 0x9a, 0x22}
	sound     = []byte{0xaf, 1, 0x21, 0x10}
)

type harness struct {
	*relay
	output []message
	event  map[string]fields
}

func setup(strict bool) *harness {
	h := &harness{event: make(map[string]fields)}
	h.relay = newRelay(options{strict: strict, watchdog: 400, freeze: 200},
		func(m message) error { h.output = append(h.output, m); return nil },
		func(name string, f fields) { h.event[name] = f })
	return h
}
func (h *harness) feed(g *generation, ts uint32, p []byte, now int64) {
	kind := video
	if p[0] == 0xaf {
		kind = audio
	}
	h.media(g, message{kind: kind, ts: ts, data: p}, now)
}

func (h *harness) start(id int64, now int64) *generation {
	g := &generation{id: id, lastAudio: now}
	for _, p := range [][]byte{avc, aac, idr} {
		h.feed(g, 0, p, now)
	}
	return g
}

func TestStrictHeaderChange(t *testing.T) {
	for _, p := range [][]byte{avc, aac} {
		h := setup(true)
		a, b := h.start(1, 0), h.start(2, 0)
		changed := bytes.Clone(p)
		if p[0] == 0xaf {
			changed[2] = 0x12
			changed[3] = 0x10
		} else {
			changed[8]++
		}
		h.feed(b, 1, changed, 10)
		h.feed(b, 2, idr, 20)
		if !b.retired || len(b.gop) != 0 || h.standby != nil || h.active != a {
			t.Fatal("rejected standby retained")
		}
		h.disconnect(a, 21)
		h.tick(250)
		if !h.filling || h.active != nil || h.counts.freeze == 0 || h.counts.silent == 0 {
			t.Fatal("missing replacement media")
		}
		for _, m := range h.output {
			if bytes.Equal(m.data, changed) {
				t.Fatal("rejected header reached destination")
			}
		}
	}
}

func TestRecheckContractAtPromotion(t *testing.T) {
	h := setup(true)
	a, b := h.start(1, 0), h.start(2, 0)
	b.avc = bytes.Clone(b.avc)
	b.avc[8]++
	h.disconnect(a, 50)
	if !h.filling || h.active != nil || h.standby != nil {
		t.Fatal("stale contract promoted")
	}
}

func TestThirdGeneration(t *testing.T) {
	h := setup(true)
	a, b := h.start(1, 0), h.start(2, 0)
	c := &generation{id: 3}
	for _, p := range [][]byte{avc, aac, predicted} {
		h.feed(c, 0, p, 10)
	}
	if h.standby != b || b.retired {
		t.Fatal("unready candidate displaced standby")
	}
	h.feed(c, 33, idr, 33)
	h.feed(b, 66, predicted, 66)
	h.feed(b, 99, idr, 99)
	h.disconnect(a, 100)
	if !b.retired || h.active != c || h.filling {
		t.Fatal("superseded generation stole the slot")
	}
}

func TestAudioOnlyActive(t *testing.T) {
	h := setup(true)
	a, b := h.start(1, 0), h.start(2, 0)
	for i := int64(21); i <= 2100; i += 21 {
		h.feed(a, uint32(i), sound, i)
		h.feed(a, 0, predicted, i) // repeated timestamp is not progress
		h.feed(b, uint32(i), predicted, i)
		h.tick(i)
	}
	if h.active != b || !a.retired || h.counts.failovers != 1 || h.event["failover"]["reason"] != "video_stalled" {
		t.Fatal("audio masked stalled video")
	}
}

func TestStaleStandbyAndFreezeRecovery(t *testing.T) {
	h := setup(true)
	a, _ := h.start(1, 0), h.start(2, 0)
	h.tick(400)
	h.tick(950)
	if !h.filling || h.active != nil || h.counts.freeze == 0 || h.counts.silent < 20 {
		t.Fatal("stale buffer was used")
	}
	h.feed(a, 1000, predicted, 951)
	if !h.filling {
		t.Fatal("predicted frame ended freeze")
	}
	last := h.latest()
	h.feed(a, 1033, idr, 984)
	if h.filling || h.active != a || h.latest() <= last {
		t.Fatal("IDR failed to resume")
	}
}

func TestHeaderChangeNeedsFreshIDR(t *testing.T) {
	h := setup(false)
	a, b := h.start(1, 0), h.start(2, 0)
	p := bytes.Clone(avc)
	p[8]++
	h.feed(b, 0, p, 10)
	h.feed(b, 1, predicted, 11)
	if h.standby != nil || len(b.gop) != 0 {
		t.Fatal("kept obsolete GOP")
	}
	h.feed(b, 33, idr, 33)
	h.disconnect(a, 34)
	if h.active != b || !bytes.Equal(h.output[len(h.output)-3].data, p) || !bytes.Equal(h.output[len(h.output)-1].data, idr) {
		t.Fatal("wrong replay order")
	}
}

func TestAdmissionAndBounds(t *testing.T) {
	h := setup(true)
	g := &generation{id: 1}
	flaggedSPS := bytes.Clone(idr)
	flaggedSPS[9] = 0x67
	for _, p := range [][]byte{idr, avc, idr, aac, predicted, flaggedSPS, idr[:10]} {
		h.feed(g, 1, p, 0)
	}
	if len(h.output) != 0 || h.active != nil {
		t.Fatal("invalid admission")
	}
	h.feed(g, 0xfffffff0, idr, 1)
	h.feed(g, 17, predicted, 34)
	if h.last[1] != 33 {
		t.Fatal("timestamp rollover")
	}
	b := h.start(2, 50)
	h.feed(b, 10001, predicted, 60)
	if h.standby != nil || len(b.gop) > 0 {
		t.Fatal("duration bound")
	}
	h.feed(b, 10010, idr, 66)
	b.size = maxGOPBytes
	h.feed(b, 10012, predicted, 70)
	if h.standby != nil || len(b.gop) > 0 {
		t.Fatal("memory bound")
	}
}

func TestAudioContinuityAndSkew(t *testing.T) {
	h := setup(true)
	a, b := h.start(1, 0), h.start(2, 0)
	for i := int64(1); i <= 30; i++ {
		for _, g := range []*generation{a, b} {
			h.feed(g, uint32(i*33), predicted, i*33)
			skew := int64(0)
			if g == b {
				skew = 2600
			}
			h.feed(g, uint32(i*33-skew), sound, i*33)
		}
	}
	before := h.last[0]
	h.disconnect(a, 991)
	h.feed(b, uint32(int32(-1589)+int32(b.origin)), sound, 1011)
	if h.event["failover"]["alignment"] != "frame-accurate" || b.target[0]-b.target[1] < 2000 || h.last[0] <= before || h.last[0]-before > 66 {
		t.Fatalf("alignment %v", h.event)
	}
	h.feed(b, 2000, predicted, 2000)
	h.feed(b, 3000, predicted, 3000)
	h.feed(b, 3200, predicted, 3200)
	h.tick(3200)
	if h.counts.holeFrames < 60 {
		t.Fatal("audio hole not covered")
	}
	h.feed(b, 1500, sound, 4100)
	if h.counts.holes == 0 || !bytes.Equal(h.output[len(h.output)-1].data, sound) {
		t.Fatal("lost real audio after gap")
	}
	b.target[0] -= 60000
	old := h.last[0]
	h.feed(b, 1521, sound, 4121)
	if h.last[0] != old+21 {
		t.Fatal("persistent audio skew did not resync")
	}
}

func TestRepeatedAlignedPromotions(t *testing.T) {
	h := setup(true)
	a := h.start(1, 0)
	for cycle := int64(2); cycle <= 6; cycle++ {
		b := h.start(cycle, 0)
		for i := int64(1); i < 30; i++ {
			if cycle == 2 {
				h.feed(a, uint32(i*33), predicted, i*33)
			}
			h.feed(b, uint32(i*33), predicted, i*33)
		}
		h.disconnect(a, 958)
		if !strings.HasPrefix(h.event["failover"]["alignment"].(string), "frame-accurate") {
			t.Fatal("lost alignment")
		}
		a = b
	}
	if h.latest() > 1200 {
		t.Fatalf("accumulated GOP drift %d", h.latest())
	}
}

func TestPrivateHandoff(t *testing.T) {
	h := setup(true)
	a, b := h.start(1, 0), h.start(2, 0)
	act := func(g *generation, action, id string) {
		data := appendAMF(appendAMF(nil, "onTheseus"), object{"parent": 1.0, "action": action, "commit_id": id})
		h.media(g, message{kind: metadata, data: data}, 0)
	}
	for i, action := range []string{"abort", "commit"} {
		c := &generation{id: int64(i + 3)}
		act(c, "prepare", "private")
		for _, p := range [][]byte{avc, aac, idr} {
			h.feed(c, 0, p, 0)
		}
		act(c, "commit", "wrong")
		if h.active != a || h.standby != b {
			t.Fatal("planned candidate leaked into automatic selection")
		}
		act(c, action, "private")
		if i == 0 && (!c.retired || h.active != a) {
			t.Fatal("abort changed active")
		}
		if i == 1 && (h.active != c || !a.retired || h.standby != b) {
			t.Fatal("commit failed")
		}
	}
	for _, m := range h.output {
		if bytes.Contains(m.data, []byte("private")) {
			t.Fatal("leaked control data")
		}
	}
	meta := appendAMF(appendAMF(appendAMF(nil, "@setDataFrame"), "onMetaData"), object{"width": 1280.0, "private": "secret"})
	if p := publicMetadata(meta); !bytes.Contains(p, []byte("width")) || bytes.Contains(p, []byte("secret")) {
		t.Fatal("metadata filter")
	}
}

func TestReorderedHandoffKeepsDTSIntervals(t *testing.T) {
	h := setup(true)
	a := &generation{id: 1}
	b := &generation{id: 2}
	for _, p := range [][]byte{avc, aac} {
		h.feed(a, 0, p, 0)
		h.feed(b, 0, p, 0)
	}
	picture := func(p []byte, offset byte) []byte {
		v := bytes.Clone(p)
		v[4] = offset
		return v
	}
	h.feed(a, 0, picture(idr, 66), 0)
	h.feed(b, 0, picture(idr, 66), 1)
	h.feed(b, 33, picture(predicted, 133), 34)
	h.feed(b, 66, picture(predicted, 33), 67)
	h.feed(a, 100, picture(predicted, 133), 100)
	h.feed(a, 133, picture(predicted, 33), 133)
	h.feed(a, 166, picture(predicted, 33), 166)
	n := len(h.output)
	h.disconnect(a, 167)
	if len(h.output) != n+1 || h.event["failover"]["queued_video_replay"] != 2 {
		t.Fatal("incomplete standby reference group was published")
	}
	h.feed(b, 99, picture(predicted, 33), 168)
	var dts []int64
	for _, m := range h.output[n:] {
		if m.kind == video && m.data[1] == 1 {
			dts = append(dts, int64(m.ts))
		}
	}
	if len(dts) != 4 || dts[0]+66 < 233+33 || dts[1]-dts[0] != 33 || dts[2]-dts[1] != 33 || dts[3]-dts[2] != 33 {
		t.Fatalf("presentation overlap or compressed replay: %v", dts)
	}
	if compositionOffset([]byte{0, 1, 255, 255, 254}) != -2 {
		t.Fatal("signed composition offset")
	}
}

func TestStalledAudioClockAndRecovery(t *testing.T) {
	for _, repeated := range []bool{false, true} {
		h := setup(true)
		a := h.start(1, 0)
		h.feed(a, 21, sound, 21)
		for now := int64(33); now <= 660; now += 33 {
			h.feed(a, uint32(now), predicted, now)
			if repeated {
				h.feed(a, 21, sound, now)
			}
			h.tick(now)
			if now >= 132 && h.last[1]-h.last[0] > 66 {
				t.Fatalf("uncovered audio at %d: %v", now, h.last)
			}
		}
		if h.active != a || h.counts.holeFrames == 0 {
			t.Fatal("missing audio did not receive silence")
		}
		h.feed(a, 672, sound, 672)
		if !bytes.Equal(h.output[len(h.output)-1].data, sound) {
			t.Fatal("real audio did not resume")
		}
		var last int64
		for _, m := range h.output {
			if m.kind != audio || m.data[1] != 1 {
				continue
			}
			if gap := int64(m.ts) - last; gap <= 0 || gap > 45 {
				t.Fatalf("audio gap %d", gap)
			}
			last = int64(m.ts)
		}
	}
}

func TestAudioTimestampWrapAndDuplicate(t *testing.T) {
	h := setup(true)
	a := h.start(1, 0)
	h.feed(a, ^uint32(0)-10, sound, 10)
	h.feed(a, 11, sound, 31)
	h.feed(a, 11, sound, 100)
	h.feed(a, 10, sound, 110)
	if a.lastAudio != 31 || a.lastAudioDTS != 11 {
		t.Fatalf("audio progress %d / %d", a.lastAudio, a.lastAudioDTS)
	}
}
