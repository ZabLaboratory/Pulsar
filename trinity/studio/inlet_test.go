package main

import (
	"bytes"
	"encoding/binary"
	"net"
	"testing"
	"time"
)

func testGateway(t *testing.T, fps, frames int) (*inlet, func() net.Conn) {
	t.Helper()
	listener, err := net.ListenTCP("tcp4", &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { listener.Close() })
	in, err := openInlet(listener.Addr().String(), 4, fps, frames)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(in.shutdown)
	return in, func() net.Conn {
		t.Helper()
		if err := listener.SetDeadline(time.Now().Add(3 * time.Second)); err != nil {
			t.Fatal(err)
		}
		c, err := listener.AcceptTCP()
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { c.Close() })
		if err := c.SetWriteDeadline(time.Now().Add(3 * time.Second)); err != nil {
			t.Fatal(err)
		}
		return c
	}
}

func sendSample(t *testing.T, c net.Conn, tick uint64, data string) {
	t.Helper()
	buf := binary.LittleEndian.AppendUint64(nil, tick)
	if _, err := c.Write(append(buf, data...)); err != nil {
		t.Fatal(err)
	}
}

func expectSample(t *testing.T, in *inlet, tick uint64, want string) {
	t.Helper()
	dst := []byte("----")
	got := in.copyFrame(tick, dst)
	present := want != ""
	if !present {
		want = "----"
	}
	if got != present || string(dst) != want {
		t.Fatalf("tick %d returned %t and %q, want %t and %q", tick, got, dst, present, want)
	}
}

func waitForEnd(t *testing.T, in *inlet) {
	t.Helper()
	select {
	case <-in.done:
	case <-time.After(2 * time.Second):
		t.Fatal("reader did not stop at the end of the show")
	}
}

func TestInletReconnectPreservesQueuedSamples(t *testing.T) {
	in, accept := testGateway(t, 25, 4)
	first := accept()
	sendSample(t, first, 0, "zero")
	sendSample(t, first, 1, "orig")
	sendSample(t, first, 2, "xx") // Truncated PCM or video cannot be committed.
	first.Close()
	if err := in.prime(time.Now().Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	second := accept()
	sendSample(t, second, 0, "old0")
	sendSample(t, second, 1, "old1")
	sendSample(t, second, 3, "new3")
	// The sender can keep its socket open after the last tick. No redial
	// or final EOF is needed. All three buffers now hold useful samples.
	waitForEnd(t, in)
	expectSample(t, in, 0, "zero")
	expectSample(t, in, 1, "orig")
	expectSample(t, in, 2, "")
	expectSample(t, in, 3, "new3")
	if len(in.spare) != 3 {
		t.Fatal("lost a receive buffer across a partial read")
	}
}

func TestInletStallAndReplay(t *testing.T) {
	for _, stall := range []string{"silent", "partial"} {
		t.Run(stall, func(t *testing.T) {
			in, accept := testGateway(t, 30, 10)
			first := accept()
			sendSample(t, first, 0, "zero")
			if err := in.prime(time.Now().Add(time.Second)); err != nil {
				t.Fatal(err)
			}
			expectSample(t, in, 0, "zero")
			if stall == "partial" {
				sendSample(t, first, 1, "x")
			}
			for tick := uint64(1); tick < 8; tick++ {
				expectSample(t, in, tick, "")
			}
			second := accept()
			// More stale samples than the entire buffer pool must not crowd out
			// the next useful sample while the show is doing other work.
			for tick := uint64(0); tick < 8; tick++ {
				sendSample(t, second, tick, "late")
			}
			sendSample(t, second, 9, "live")
			waitForEnd(t, in)
			expectSample(t, in, 8, "")
			expectSample(t, in, 9, "live")
		})
	}
}

func TestInletRepeatedDisconnect(t *testing.T) {
	in, accept := testGateway(t, 25, 3)
	first := accept()
	sendSample(t, first, 0, "zero")
	first.Close()
	if err := in.prime(time.Now().Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	expectSample(t, in, 0, "zero")
	accept().Close()
	c := accept()
	sendSample(t, c, 1, "one!")
	c.Close()
	c = accept()
	sendSample(t, c, 2, "two!")
	waitForEnd(t, in)
	expectSample(t, in, 1, "one!")
	expectSample(t, in, 2, "two!")
}

func TestInletRequiresTickZero(t *testing.T) {
	in, accept := testGateway(t, 25, 3)
	sendSample(t, accept(), 1, "late")
	waitForEnd(t, in)
	if in.prime(time.Now().Add(time.Second)) == nil {
		t.Fatal("started without tick zero")
	}
}

func TestInletShutdownDuringRead(t *testing.T) {
	in, accept := testGateway(t, 1, 4)
	first := accept()
	sendSample(t, first, 0, "zero")
	first.Close()
	if err := in.prime(time.Now().Add(time.Second)); err != nil {
		t.Fatal(err)
	}
	c := accept()
	if _, err := c.Write(bytes.Repeat([]byte{1}, 3)); err != nil {
		t.Fatal(err)
	}
	// The frame timeout is three seconds at one fps.
	start := time.Now()
	expectSample(t, in, 1, "")
	if time.Since(start) >= time.Second {
		t.Fatal("show waited on a partial header")
	}
	go in.shutdown()
	select {
	case <-in.done:
	case <-time.After(time.Second):
		t.Fatal("shutdown waited on a partial header")
	}
}

func TestParallelGatewayCopiesReturnEachBuffer(t *testing.T) {
	rows, err := makeRows(1024, 512)
	if err != nil {
		t.Fatal(err)
	}
	show := Show{Width: 1024, Height: 512, FPS: 60, Sources: []Source{{Name: "left", Epoch: 1}, {Name: "right", Epoch: 1}}}
	feeds := make([]feed, 2)
	n := rows.Capacity() + 3200
	want := make([][]byte, 2)
	for j := range feeds {
		in := &inlet{ready: make(chan liveFrame, 1), spare: make(chan []byte, 1)}
		want[j] = bytes.Repeat([]byte{byte(j + 1)}, n)
		in.ready <- liveFrame{0, bytes.Clone(want[j])}
		feeds[j].inlet = in
	}
	b, err := samples(&show, feeds, 0, make([]byte, 0, 2*n+512), rows)
	if err != nil {
		t.Fatal(err)
	}
	for j, f := range feeds {
		select {
		case buf := <-f.inlet.spare:
			clear(buf)
		default:
			t.Fatal("gateway buffer was not returned")
		}
		line := bytes.IndexByte(b, '\n')
		if line < 0 || len(b) < line+1+n || !bytes.Equal(b[line+1:line+1+n], want[j]) {
			t.Fatalf("invalid source %d", j)
		}
		b = b[line+1+n:]
	}
	if len(b) != 0 {
		t.Fatal("trailing data")
	}
}
