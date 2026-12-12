package main

import (
	"context"
	"encoding/binary"
	"fmt"
	"io"
	"net"
	"net/netip"
	"sync/atomic"
	"time"
)

// A gateway owns device capture and timing. It sends a continuous local
// stream of [show tick u64 LE][BGRA][stereo S16]. The receiver never waits
// on a stalled gateway during a show. Read-ahead is bounded to three raw or up to eight row-mode slots.
type liveFrame struct {
	tick uint64
	data []byte
}
type inlet struct {
	rows    rowMode
	encoded bool
	filled  chan struct{}
	spare   chan []byte
	ready   chan liveFrame
	pending liveFrame
	wanted  atomic.Uint64 // first tick the show has not yet requested
	cancel  context.CancelFunc
	done    chan struct{}
}

func validAddress(addr string) bool {
	a, e := netip.ParseAddrPort(addr)
	return e == nil && a.Addr().Is4() && a.Addr().IsLoopback() && a.Port() != 0
}

func openInlet(addr string, size, fps, frames int) (*inlet, error) {
	return connectInlet(addr, size, fps, frames, rowMode{}, false)
}

func connectInlet(addr string, size, fps, frames int, rows rowMode, encoded bool) (*inlet, error) {
	if !validAddress(addr) {
		return nil, fmt.Errorf("expected literal IPv4 loopback address and port")
	}
	c, err := net.DialTimeout("tcp4", addr, 2*time.Second)
	if err != nil {
		return nil, err
	}
	ctx, cancel := context.WithCancel(context.Background())
	depth := 3
	if rows.Overhead() != 0 {
		depth = min(8, max(3, (64<<20)/(size+rows.Overhead())))
	}
	f := &inlet{rows: rows, encoded: encoded, filled: make(chan struct{}), spare: make(chan []byte, depth), ready: make(chan liveFrame, depth), cancel: cancel, done: make(chan struct{})}
	for range depth {
		f.spare <- make([]byte, size+rows.Overhead())
	}
	timeout := max(250*time.Millisecond, 3*time.Second/time.Duration(fps))
	go f.read(ctx, c, addr, timeout, uint64(frames))
	return f, nil
}

// Only the reader owns the connection. Keep queued samples across a loss and
// back off until a replacement delivers a new sample, not just a TCP handshake.
func (f *inlet) read(ctx context.Context, c net.Conn, addr string, timeout time.Duration, frames uint64) {
	defer close(f.done)
	defer close(f.ready)
	const initial = 25 * time.Millisecond
	delay := initial
	dialer := net.Dialer{Timeout: 500 * time.Millisecond}
	var next uint64
	for {
		if c != nil {
			before := next
			next = f.receive(ctx, c, timeout, next, frames)
			if next == 0 || next == frames {
				return
			}
			if next > before {
				delay = initial
			}
		}
		select {
		case <-ctx.Done():
			return
		case <-time.After(delay):
		}
		if f.wanted.Load() >= frames {
			return
		}
		delay = min(2*delay, 500*time.Millisecond)
		c, _ = dialer.DialContext(ctx, "tcp4", addr)
	}
}

func (f *inlet) receive(ctx context.Context, c net.Conn, timeout time.Duration, next, frames uint64) uint64 {
	defer c.Close()
	stop := context.AfterFunc(ctx, func() { c.Close() })
	defer stop()

	var header [8]byte
	var prev uint64
	target := min(frames, uint64(cap(f.ready)))
	for first := true; next < frames; first = false {
		var b []byte
		select {
		case b = <-f.spare:
		case <-ctx.Done():
			return next
		}
		// Prime has its own startup deadline. Once running, one absolute
		// deadline covers both header and payload, including partial reads.
		if next > 0 {
			if err := c.SetReadDeadline(time.Now().Add(timeout)); err != nil {
				f.spare <- b
				return next
			}
		}
		b = b[:cap(b)]
		// Borrow the unused bitmap prefix for the timestamp until packing.
		// Read the complete gateway packet with one receive when possible.
		head := header[:]
		whole := !f.encoded && f.rows.Overhead() >= 8
		if whole {
			head = b[f.rows.Overhead()-8:]
		}
		if _, err := io.ReadFull(c, head); err != nil {
			f.spare <- b
			return next
		}
		i := binary.LittleEndian.Uint64(head)
		if (next == 0 && i != 0) || (!first && i <= prev) || i >= frames {
			f.spare <- b
			return next
		}
		prev = i
		if f.encoded {
			n, err := f.rows.readSample(c, b)
			if err != nil {
				f.spare <- b
				return next
			}
			b = b[:n]
		} else if !whole {
			if _, err := io.ReadFull(c, b[f.rows.Overhead():]); err != nil {
				f.spare <- b
				return next
			}
		}
		// A replacement may replay part of the show. Discard its stale
		// samples here without consuming slots or relabeling any media.
		if i < next || i < f.wanted.Load() {
			f.spare <- b
			continue
		}
		if !f.encoded && f.rows.Overhead() != 0 {
			n := f.rows.Pack(b)
			n += copy(b[n:], b[f.rows.Capacity():])
			b = b[:n]
		}
		f.ready <- liveFrame{i, b}
		if next < target && i+1 >= target {
			close(f.filled)
		}
		next = i + 1
	}
	return next
}

func (f *inlet) shutdown() { f.cancel(); <-f.done }

func (f *inlet) prime(deadline time.Time) error {
	select {
	case p, ok := <-f.ready:
		if !ok || p.tick != 0 {
			return fmt.Errorf("gateway must supply tick zero")
		}
		f.pending = p
		return nil
	case <-time.After(time.Until(deadline)):
		return fmt.Errorf("gateway startup timed out")
	}
}

func (f *inlet) copyFrame(i uint64, dst []byte) bool {
	return f.take(i, dst) != 0
}
func (f *inlet) take(i uint64, dst []byte) int {
	data := f.claim(i)
	if data == nil {
		return 0
	}
	n := copy(dst, data)
	f.spare <- data
	return n
}

// claim chooses a tick synchronously. The caller owns a non-nil buffer
// exclusively and must return it to spare once the copy is complete.
func (f *inlet) claim(i uint64) []byte {
	defer f.wanted.Store(i + 1)
	// Do not drain an arbitrarily large backlog on the critical path.
	for range cap(f.ready) {
		if f.pending.data == nil {
			select {
			case p, ok := <-f.ready:
				if !ok {
					return nil
				}
				f.pending = p
			default:
				return nil
			}
		}
		p := f.pending
		if p.tick > i {
			return nil
		}
		f.pending = liveFrame{}
		if p.tick == i {
			return p.data
		}
		f.spare <- p.data
	}
	return nil
}
