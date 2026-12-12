package main

import (
	"bytes"
	"context"
	"net"
	"os"
	"path/filepath"
	"testing"
	"time"
	"unsafe"
)

func TestPTPWireAndDiscipline(t *testing.T) {
	for _, kind := range []byte{syncMsg, followUp, delayReq, delayResp, announce} {
		m := ptp{kind: kind, seq: 65535, domain: 127, origin: time.Now().UnixNano(), correction: -105}
		m.id[2] = 3
		m.requester[4] = 5
		wire := m.wire()
		r, ok := parsePTP(wire)
		if !ok || r.origin != m.origin || r.correction != m.correction || r.id != m.id || r.seq != m.seq || kind == delayResp && r.requester != m.requester || kind == announce && r.gm[2] != 3 {
			t.Fatal(r)
		}
		be.PutUint32(wire[40:], 1000000000)
		if _, ok = parsePTP(wire); ok {
			t.Fatal("bad nanoseconds accepted")
		}
		if _, ok = parsePTP(wire[:30]); ok {
			t.Fatal("truncated message accepted")
		}
	}
	v := newClock()
	previous := v.origin
	o, d, ok := v.discipline(100, 3000200, 3000300, 400)
	if !ok || o != 3000000 || d != 100 || v.origin >= previous {
		t.Fatal(o, d, ok)
	}
	if _, _, ok = v.discipline(0, 4000000001, 0, 0); ok {
		t.Fatal("unbounded step")
	}
}
func TestPTPLoopback(t *testing.T) {
	socket, e := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 2)})
	if e != nil {
		t.Skip("no second loopback address")
	}
	c := testConfig()
	c.port = socket.LocalAddr().(*net.UDPAddr).Port
	socket.Close()
	c.bind = "127.0.0.2"
	c.domain = 127
	slave := c
	slave.bind = "127.0.0.1"
	ctx, stop := context.WithTimeout(context.Background(), 1100*time.Millisecond)
	defer stop()
	ch := make(chan error, 1)
	go func() { _, e := ptpRun(ctx, "ptp-master", c); ch <- e }()
	result, e := ptpRun(ctx, "ptp-slave", slave)
	must(t, <-ch)
	must(t, e)
	t.Log(result)
}
func TestSegmentReassembly(t *testing.T) {
	for _, depth := range []int{8, 10} {
		f := videoFormat{640, 8, depth, 25}
		data := make([]byte, f.size())
		for i := range data {
			data[i] = byte(i * 13)
		}
		var packets [][]byte
		seq := uint32(65535)
		must(t, f.packetize(data, 11, 123, &seq, func(b []byte) error { packets = append(packets, b); return nil }))
		if be.Uint16(packets[1][12:]) != 1 {
			t.Fatal("extended sequence lost")
		}
		v := videoReceiver{format: f}
		for i := len(packets) - 1; i >= 1; i-- {
			if len(packets[i]) > 1220 {
				t.Fatal("fragmented")
			}
			if a, _ := v.feed(packets[i]); a != nil {
				t.Fatal("premature complete")
			}
		}
		if a, _ := v.feed(packets[1]); a != nil {
			t.Fatal("duplicate forged completeness")
		}
		foreign := bytes.Clone(packets[0])
		foreign[11]++
		if a, _ := v.feed(foreign); a != nil {
			t.Fatal("SSRC changed")
		}
		a, ts := v.feed(packets[0])
		if ts != 11 || !bytes.Equal(a, data) {
			t.Fatal("incorrect payload")
		}
		for ts := uint32(30); ts < 60; ts++ {
			be.PutUint32(packets[0][4:], ts)
			v.feed(packets[0])
		}
		if len(v.frames) > 4 || v.dropped == 0 {
			t.Fatal("unbounded receiver")
		}
	}
	now := time.Now().UnixNano()
	recovered := nearNS(uint32(ticks90(now)), now)
	if recovered > now || now-recovered > 11112 {
		t.Fatal(recovered)
	}
}
func TestST2110LoopbackStore(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "frames.db")
	c := testConfig()
	c.width = 64
	c.height = 32
	c.depth = 10
	c.fps = 25
	c.input = filepath.Join(dir, "input.raw")
	raw := bytes.Repeat([]byte{0x42}, 64*32*5/2*3)
	must(t, os.WriteFile(c.input, raw, 0600))
	socket, e := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	must(t, e)
	c.port = socket.LocalAddr().(*net.UDPAddr).Port
	socket.Close()
	ctx, cancel := context.WithTimeout(context.Background(), 1300*time.Millisecond)
	defer cancel()
	ch := make(chan error, 1)
	go func() { _, e := videoRun(ctx, "st2110-receive", c, path); ch <- e }()
	time.Sleep(350 * time.Millisecond)
	_, e = videoRun(ctx, "st2110-send", c, "")
	must(t, e)
	must(t, <-ch)
	s, e := openStore(path, 0, 0)
	must(t, e)
	defer s.Close()
	v, e := s.inspect(c.name, true)
	must(t, e)
	if v["samples_video"] != int64(3) || v["audit"].(object)["integrity_ok"] != true {
		t.Fatal(v)
	}
}
func TestNDIGate(t *testing.T) {
	t.Setenv("CONCORDIA_NDI_LIB", "relative.dll")
	if _, e := runtimePath(); e == nil {
		t.Fatal("relative library accepted")
	}
	if ndiName("HOST (cam 1)") == ndiName("HOST [cam 1]") || ndiName("  ") != "" || !nameRE.MatchString(ndiName("HOST (cam 1)")) {
		t.Fatal("NDI identity")
	}
	if unsafe.Sizeof(uintptr(0)) == 8 && (unsafe.Sizeof(ndiVideo{}) != 72 || unsafe.Sizeof(ndiAudio{}) != 56 || unsafe.Sizeof(receiver{}) != 40) {
		t.Fatal("incorrect NDI ABI")
	}
}
