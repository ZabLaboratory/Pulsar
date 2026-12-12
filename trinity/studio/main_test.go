package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"fmt"
	"io"
	"strings"
	"testing"
)

func TestManifest(t *testing.T) {
	good := Show{Width: 1280, Height: 720, FPS: 30, Frames: 300, Ring: 3, AgeMS: 50, Sources: []Source{{Name: "cam", Video: "v", Audio: "a"}}, Cues: []Cue{{Keys: []int{-1, -1}, Gains: []int{1000}}}}
	if good.validate(options{}) != nil {
		t.Fatal("valid manifest rejected")
	}
	for _, bad := range []func(*Show){
		func(s *Show) { s.Width = 7 }, func(s *Show) { s.FPS = 59 }, func(s *Show) { s.Ring = 240 },
		func(s *Show) { s.Sources = append(s.Sources, s.Sources[0]) }, func(s *Show) { s.Cues = nil },
		func(s *Show) { s.Cues = append(s.Cues, s.Cues[0]) },
	} {
		copy := good
		bad(&copy)
		if copy.validate(options{}) == nil {
			t.Fatal("invalid show accepted")
		}
	}
	if good.validate(options{restore: "closed"}) == nil {
		t.Fatal("allowed cues with restore")
	}
	for _, bad := range []string{"localhost:5", "0.0.0.0:6", "192.0.2.1:9", "127.0.0.1:0", "[::1]:3"} {
		if validAddress(bad) {
			t.Fatal(bad)
		}
	}
	if !validAddress("127.0.0.1:12345") {
		t.Fatal("loopback rejected")
	}
}
func TestRecordedPacket(t *testing.T) {
	sample := func(header string) []byte {
		return append(binary.LittleEndian.AppendUint32(nil, uint32(len(header))), header...)
	}
	one := sample("PCF5R 0 format\n-\nmedia")
	two := sample("PCF5R 1 format\n-\nmedia")
	reader := bytes.NewReader(append(append([]byte(nil), one...), two...))
	for i, expected := range [][]byte{one, two} {
		p, err := recordedPacket(reader, make([]byte, len(expected)), i, "format", i == 1)
		if err != nil || !bytes.Equal(p, expected) {
			t.Fatalf("frame %d: %v", i, err)
		}
	}
	for _, invalid := range [][]byte{nil, one[:3], one[:len(one)-1], two, append(one, 0), sample(""), sample("PCF5 0 format\n"), sample("PCF5R 0 format2\n"), {255, 255, 255, 255}} {
		if _, err := recordedPacket(bytes.NewReader(invalid), make([]byte, 80), 0, "format", true); err == nil {
			t.Fatalf("accepted %x", invalid)
		}
	}
}

func TestRecordedShow(t *testing.T) {
	s := Show{Width: 80, Height: 44, FPS: 60, Frames: 30, Ring: 3, Sources: []Source{{Name: "cam", Live: "127.0.0.1:12345", LiveRows: true}}}
	o := options{restore: "closed", restoreInputs: "packets", rows: true, twin: true, lead: 10}
	if err := s.validate(o); err != nil {
		t.Fatal(err)
	}
	for _, change := range []func(*options){
		func(o *options) { o.restore = "" }, func(o *options) { o.restoreInputs = "" },
		func(o *options) { o.lead = 0 }, func(o *options) { o.twin = false },
		func(o *options) { o.retain = true }, func(o *options) { o.control = true },
		func(o *options) { o.preload = 1 }, func(o *options) { o.rows = false },
	} {
		invalid := o
		change(&invalid)
		if s.validate(invalid) == nil {
			t.Fatalf("accepted %+v", invalid)
		}
	}
}

type incompleteWrite struct{}

func (incompleteWrite) Write(b []byte) (int, error) { return len(b) - 1, nil }

func TestReceiptWriter(t *testing.T) {
	var dst bytes.Buffer
	w := newReceiptWriter(&dst)
	p := []byte{0}
	for i := 0; i < 256; i++ {
		p[0] = byte(i)
		if n, err := w.Write(p); n != 1 || err != nil {
			t.Fatal(n, err)
		}
	}
	if w.finish() != nil || w.finish() != nil || dst.Len() != 256 {
		t.Fatal("receipt drain incomplete")
	}
	for i, b := range dst.Bytes() {
		if b != byte(i) {
			t.Fatal("receipt reordered or aliased")
		}
	}
	failed := newReceiptWriter(incompleteWrite{})
	_, _ = failed.Write(p)
	<-failed.done
	if _, err := failed.Write(p); err != io.ErrShortWrite || failed.finish() != io.ErrShortWrite {
		t.Fatal("write error was lost")
	}
}

func TestLiveControl(t *testing.T) {
	cue := "{\"At\":3,\"Keys\":[-1,-1],\"Gains\":[500]}\n"
	q := make(chan Cue, 3)
	fail := make(chan error, 1)
	readControl(strings.NewReader(cue+cue), 1, 10, q, fail)
	if len(q) != 1 || len(fail) != 1 {
		t.Fatal("duplicate live cue")
	}
	if string(appendCue(nil, <-q)) != "3 0 0 0 -1 -1 500 0 0 0 0 0 0 0\n" {
		t.Fatal("wrong wire order")
	}
}
func TestOutput(t *testing.T) {
	for _, size := range []int{55, 1 << 20, 1<<20 + 11} {
		buf := bytes.Repeat([]byte{123}, size)
		want := sha256.Sum256(buf)
		if size >= 1<<20 {
			var leaves string
			for i := 0; i < 4; i++ {
				leaves += fmt.Sprintf("%x", sha256.Sum256(buf[i*size/4:(i+1)*size/4]))
			}
			want = sha256.Sum256([]byte(leaves))
		}
		got := snapshotDigest(buf, nil)
		dst := make([]byte, size)
		if snapshotDigest(dst, buf) != want || !bytes.Equal(dst, buf) {
			t.Fatal("private snapshot differs")
		}
		if got != want {
			t.Fatal(hex.EncodeToString(got[:]))
		}
	}
}
func TestLiveGap(t *testing.T) {
	f := inlet{ready: make(chan liveFrame, 3), spare: make(chan []byte, 3)}
	f.ready <- liveFrame{1, []byte{1}}
	f.ready <- liveFrame{3, []byte{3}}
	b := make([]byte, 1)
	if f.copyFrame(2, b) || !f.copyFrame(3, b) || b[0] != 3 || f.copyFrame(4, b) {
		t.Fatal("late or future sample")
	}
}
