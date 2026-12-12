package main

import (
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"testing"
	"time"
)

// Simulate the shared ring independently of the Windows mapping. Real file
// reads cross a wrap, a cue-length change and a partial final video block.
func TestInputQueue(t *testing.T) {
	const pixels = 1024 * 256 * 4
	s := &Show{Width: 1024, Height: 256, FPS: 25, Frames: 13, Ring: 2, Sources: []Source{{Name: "left", Loop: true}, {Name: "right", Loop: true}}}
	stride := 4096 + 2*(pixels+7680+2048)
	d := t.TempDir()
	raw := func(name string, data []byte) *os.File {
		path := filepath.Join(d, name)
		if err := os.WriteFile(path, data, 0600); err != nil {
			t.Fatal(err)
		}
		f, err := os.Open(path)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { f.Close() })
		return f
	}
	q := inputQueue{show: s, arena: &arena{count: 5, stride: stride, input: make([]byte, 5*stride)}}
	defer q.pending.Wait()
	for slot := range 2 {
		frames := make([]byte, 0, 12*pixels+1)
		for i := range 12 {
			frames = append(frames, bytes.Repeat([]byte{byte(i + slot)}, pixels)...)
		}
		q.feeds = append(q.feeds, feed{video: raw(fmt.Sprint("v", slot), append(frames, 0)), audio: raw(fmt.Sprint("a", slot), make([]byte, 7680))})
	}
	var prior [5][]byte
	for i := 0; i < 12; i++ {
		route := fmt.Sprintf("%d 1 0 %d -1 -1 0 0 0 0 0 0 0 0\n", i, i*50)
		p, off, err := q.frame(i, "1024 256 25 2 2 0 0", []byte(route))
		if err != nil {
			t.Fatal(err)
		}
		q.prefetch(i + 1)
		head := fmt.Sprintf("PCF5 %d 1024 256 25 2 2 0 0\n%s", i, route)
		if int(binary.LittleEndian.Uint32(p)) != len(p)-4 || off+4+len(head) != prefixBytes || !bytes.HasPrefix(p[4:], []byte(head)) {
			t.Fatal("header")
		}
		body := p[4+len(head):]
		for j := range 2 {
			_, rest, ok := bytes.Cut(body, []byte{'\n'})
			if !ok || rest[0] != byte(i+j) || rest[pixels-1] != byte(i+j) {
				t.Fatal("incorrect media", i, j)
			}
			body = rest[pixels+7680:]
		}
		if len(body) != 0 {
			t.Fatal("extra sample data")
		}
		prior[i%5] = bytes.Clone(p)
		for j := max(0, i-s.Ring); j <= i; j++ {
			packet := prior[j%5]
			at := j % 5 * stride
			if !bytes.Contains(q.arena.input[at:at+stride], packet) {
				t.Fatal("overwritten checkpoint", j)
			}
		}
	}
	if _, _, err := q.frame(12, "fmt", nil); !errors.Is(err, io.ErrUnexpectedEOF) {
		t.Fatal("accepted partial video", err)
	}
}

type testPipe func([]byte) (int, error)

func (p testPipe) Write(b []byte) (int, error) { return p(b) }
func (p testPipe) Close() error                { return nil }

func TestIndependentDelivery(t *testing.T) {
	// Primary cannot return before the backup has delivered two ticks.
	arrived := make(chan struct{})
	stalled := testPipe(func([]byte) (int, error) {
		select {
		case <-arrived:
			return 0, io.ErrClosedPipe
		case <-time.After(2 * time.Second):
			t.Error("peer blocked")
			return 0, io.ErrClosedPipe
		}
	})
	var received bytes.Buffer
	healthy := testPipe(func(b []byte) (int, error) {
		n, err := received.Write(b)
		if received.Len() == 54 {
			close(arrived)
		}
		return n, err
	})
	l := newLanes([]io.WriteCloser{stalled, healthy})
	msg := []byte("123")
	for i := range 19 {
		msg[0] = byte(i)
		if err := l.send(i, [24]byte{}, msg); err != nil {
			t.Fatal(err)
		}
	}
	l.close()
	if received.Len() != 19*27 {
		t.Fatal("incomplete delivery")
	}
	for i := range 19 {
		if received.Bytes()[27*i+24] != byte(i) {
			t.Fatal("frame reuse")
		}
	}
	short := testPipe(func(b []byte) (int, error) { return len(b) - 1, nil })
	l = newLanes([]io.WriteCloser{short})
	defer l.close()
	if l.send(0, [24]byte{}, msg) == nil {
		t.Fatal("short write")
	}
}

func TestVerifiedClipPlayout(t *testing.T) {
	// Two ticks can agree on the same media but must never share receipts.
	// An unrelated or corrupt mapping cannot populate a new entry.
	cache := newProgramStore(6, 6)
	if newProgramStore(5, 6) != nil {
		t.Fatal("unbounded cache")
	}
	media := []byte("vidpcmview")
	cache.work = make([]byte, len(media))
	scratch := make([]byte, 12288+len(media))
	mapping := &arena{results: [][]byte{bytes.Clone(media)}}
	read := func(tick int, desired []byte) ([]byte, error) {
		header := fmt.Sprintf("PGM5 %d spec\nframe=%d;output=%x;cursors;x\n", tick, tick, snapshotDigest(desired, nil))
		packet := append(binary.LittleEndian.AppendUint32(nil, uint32(len(header))), header...)
		var at time.Time
		receipt, b, err := response(bytes.NewReader(packet), tick, "spec", len(media), scratch, mapping, cache, false, &at)
		if err == nil && !bytes.HasPrefix(receipt, []byte(fmt.Sprintf("frame=%d;", tick))) {
			t.Fatal("stale receipt")
		}
		return b, err
	}
	first, err := read(0, media)
	if err != nil || string(first) != "vidpcm" {
		t.Fatal("missing snapshot", err)
	}
	mapping.results[0][3] = 'X'
	clear(scratch)
	reused, err := read(1, media)
	if err != nil || string(reused) != "vidpcm" || cache.hits != 1 {
		t.Fatal("missed reuse", err)
	}
	if _, err = read(2, []byte("vidYcmview")); err == nil {
		t.Fatal("accepted mismatched output")
	}
	updated, err := read(3, mapping.results[0])
	if err != nil || string(updated) != "vidXcm" || string(first) != "vidpcm" {
		t.Fatal("mutated queued frame", err)
	}
	if _, err = read(4, media); err == nil {
		t.Fatal("evicted entry still present")
	}
}

type drainPipe struct {
	bytes.Buffer
	ends int
}

func (p *drainPipe) Close() error { p.ends++; return nil }

func TestEOFWhenWritersDrain(t *testing.T) {
	a, b := &drainPipe{}, &drainPipe{}
	l := newLanes([]io.WriteCloser{a, b})
	defer l.close()
	if err := l.send(0, [24]byte{}, []byte("last")); err != nil {
		t.Fatal(err)
	}
	l.close()
	l.close()
	for _, p := range []*drainPipe{a, b} {
		if p.ends != 1 || p.Len() != 28 || p.String()[24:] != "last" {
			t.Fatal("EOF must follow the last write exactly once")
		}
	}
}

func TestCommitWatermark(t *testing.T) {
	data := []byte("media")
	shared := &arena{lead: 2, results: [][]byte{data}}
	for _, tc := range []struct {
		header string
		ok     bool
	}{
		{"PGR5 5 spec 5", false},
		{"PGQ5 4 5 spec 5", false},
		{"PGQ5 3 5 spec 5", true},
		{"PGQ5 2 5 spec 5", false},
	} {
		msg := fmt.Sprintf("%s\nframe=5;output=%x;cursors;x\n", tc.header, snapshotDigest(data, nil))
		packet := append(binary.LittleEndian.AppendUint32(nil, uint32(len(msg))), msg...)
		var at time.Time
		_, _, err := response(bytes.NewReader(packet), 5, "spec", len(data), make([]byte, 12288+len(data)), shared, nil, true, &at)
		if (err == nil) != tc.ok {
			t.Fatal(tc, err)
		}
	}
}
