package main

import (
	"bytes"
	"encoding/binary"
	"io"
	"testing"
)

func TestGatewayRows(t *testing.T) {
	mode, err := makeRows(64, 12)
	if err != nil {
		t.Fatal(err)
	}
	b := make([]byte, mode.Capacity()+16)
	dst := make([]byte, len(b))
	b[mode.Overhead()] = 2
	n := mode.Pack(b)
	sound := bytes.Repeat([]byte{7}, 16)
	copy(b[n:], sound)
	packet := b[:n+16]
	if got, err := mode.readSample(bytes.NewReader(packet), dst); err != nil || got != len(packet) || !bytes.Equal(dst[:got], packet) {
		t.Fatal("bad sample", got, err)
	}
	for _, cut := range []int{0, 3, n - 1, n, n + 15} {
		if _, err := mode.readSample(bytes.NewReader(packet[:cut]), dst); err == nil {
			t.Fatal("truncation", cut)
		}
	}
	withView := append(bytes.Clone(packet), packet[:n]...)
	if got, err := mode.split(withView, 16, true); err != nil || got != n {
		t.Fatal("split", err)
	}
	if _, err := mode.split(withView, 16, false); err == nil {
		t.Fatal("unannounced view")
	}
	if _, err := mode.split(packet, 16, true); err == nil {
		t.Fatal("missing view")
	}
	if _, err := mode.readSample(io.MultiReader(bytes.NewReader(packet[:1]), bytes.NewReader(packet[1:])), dst); err != nil {
		t.Fatal("split header", err)
	}
	packet[4] = 0
	if _, err := mode.readSample(bytes.NewReader(packet), dst); err == nil {
		t.Fatal("invalid bitmap")
	}
	binary.LittleEndian.PutUint32(packet, 0xffffffff)
	if _, err := mode.readSample(bytes.NewReader(packet), dst); err == nil {
		t.Fatal("invalid size")
	}
}

func TestStrictPlayout(t *testing.T) {
	show := Show{FPS: 60, Sources: []Source{{Name: "left"}, {Name: "right", OffsetNS: 16666666}}}
	start := []byte(";missing=2;input=")
	if !show.available(0, start) || show.available(1, start) || !show.available(1, []byte(";missing=0;input=")) {
		t.Fatal("incorrect offset treatment")
	}
	for _, bad := range []string{"", ";missing=0", ";missing=256;", ";missing=1;"} {
		if show.available(1, []byte(bad)) {
			t.Fatal(bad)
		}
	}
	good := outputStage{}
	if good.qualify(0, 0) != nil || good.qualify(1, 0) == nil || good.qualify(0, 1) == nil {
		t.Fatal("gap qualification")
	}
	for _, stage := range []outputStage{{missed: 1}, {late: 1}, {underrun: 1}} {
		if stage.qualify(0, 0) == nil {
			t.Fatal("false pass")
		}
	}
}

func TestCursorContinuity(t *testing.T) {
	show := Show{FPS: 60, Sources: []Source{{Name: "left", Epoch: 1, OffsetNS: 16666667}}}
	for _, c := range []struct {
		at    int
		value string
		valid bool
	}{
		{1, "left=missing", true},
		{2, "left=1,0,0,16666667,0,0", true},
		{2, "left=1,1,16666666,33333333,0,0", false},
		{4, "left=1,2,33333333,50000000,1,0", false},
		{4, "left=1,2,33333333,50000000,0,0", true},
		{4, "left=1,2,33333333,50000000,0,0;x", false},
		{4, "left=2,2,33333333,50000000,0,0", false},
	} {
		if show.aligned(c.at, []byte(";cursors;"+c.value)) != c.valid {
			t.Fatal(c)
		}
	}
	show.Sources[0].OffsetNS--
	if !show.aligned(1, []byte(";cursors;left=1,0,0,16666666,0,0")) {
		t.Fatal("floor offset")
	}
}
