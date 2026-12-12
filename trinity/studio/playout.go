package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"io"
	"os"
	"strconv"
	"time"

	"pulsar.local/trinity/internal/playback"
)

// Each buffer belongs to exactly one render, queue entry or writer. Receipt
// and samples may refer to the same scratch array until emit returns.
type publication struct {
	frame                                      int
	scratch, receipt, data                     []byte
	before, sent, received, verified, inputDue time.Time
}

type outputStage struct {
	receipts               io.Writer
	rows                   rowMode
	view                   bool
	raw                    []byte
	files                  []*os.File
	lanes                  *lanes
	buffered               bool
	prefix                 [24]byte
	pixels, sound, fps     int
	slowest                time.Duration
	late, underrun, missed int
	maxDelay               time.Duration
}

// Positive offsets intentionally leave the source unavailable before
// its first mapped timestamp. No later hole, including an explicit gap,
// qualifies as uninterrupted playout.
func (s Show) available(frame int, receipt []byte) bool {
	_, tail, ok := bytes.Cut(receipt, []byte(";missing="))
	mask, _, end := bytes.Cut(tail, []byte(";"))
	if !ok || !end {
		return false
	}
	got, err := strconv.ParseUint(string(mask), 10, 8)
	if err != nil {
		return false
	}
	var want uint64
	now := frameTime(frame, s.FPS).Nanoseconds()
	for k, src := range s.Sources {
		if now < src.OffsetNS {
			want |= 1 << k
		}
	}
	return got == want
}

// Fixed-rate Studio sources start at sequence zero. A clear missing
// mask alone cannot detect an old picture, a sequence jump or a wrong epoch.
func (s Show) aligned(frame int, receipt []byte) bool {
	_, tail, ok := bytes.Cut(receipt, []byte(";cursors;"))
	if !ok {
		return false
	}
	var expected [192]byte
	for j, src := range s.Sources {
		cursor, rest, more := bytes.Cut(tail, []byte(";"))
		if more != (j+1 < len(s.Sources)) {
			return false
		}
		tail = rest
		start := int((src.OffsetNS*int64(s.FPS) + 999999999) / 1000000000)
		seq := frame - start
		var want []byte
		if seq < 0 {
			want = fmt.Appendf(expected[:0], "%s=missing", src.Name)
		} else {
			pts := frameTime(seq, s.FPS).Nanoseconds()
			want = fmt.Appendf(expected[:0], "%s=%d,%d,%d,%d,0,0", src.Name, src.Epoch, seq, pts, pts+src.OffsetNS)
		}
		if !bytes.Equal(cursor, want) {
			return false
		}
	}
	return true
}

func (s *outputStage) qualify(missing, cursors int) error {
	if cursors != 0 {
		return fmt.Errorf("1080p60 failed: incorrect source cursors on %d frames", cursors)
	}
	if s.late != 0 || s.missed != 0 || s.underrun != 0 || missing != 0 {
		return fmt.Errorf("1080p60 failed: work overruns=%d late deliveries=%d underruns=%d unexpected missing=%d", s.late, s.missed, s.underrun, missing)
	}
	return nil
}

func (s *outputStage) emit(p publication, due time.Time) error {
	if !due.IsZero() {
		if s.buffered && p.verified.After(due) {
			s.underrun++
		}
		time.Sleep(time.Until(due))
	}
	start := time.Now()
	b := p.data
	video := s.pixels
	if s.rows.Overhead() != 0 {
		var err error
		if video, err = s.rows.split(b, s.sound, s.view); err != nil {
			return err
		}
	}
	parts := [][]byte{b[:video], b[video : video+s.sound], b[video+s.sound:]}
	for j, f := range s.files[1:] {
		data := parts[j]
		if s.rows.Overhead() != 0 && j != 1 {
			if s.raw == nil {
				s.raw = make([]byte, s.pixels)
			}
			s.rows.Expand(s.raw, data)
			data = s.raw
		}
		if _, err := f.Write(data); err != nil {
			return err
		}
	}
	if s.lanes != nil {
		binary.LittleEndian.PutUint64(s.prefix[16:], uint64(p.frame))
		if err := s.lanes.send(p.frame, s.prefix, b[:video+s.sound]); err != nil {
			return err
		}
	}
	end := time.Now()
	// Active work includes the full render and output writes but excludes
	// scheduled waits. Missed playout deadlines are measured independently.
	elapsed := p.verified.Sub(p.before) + end.Sub(start)
	period := time.Second / time.Duration(s.fps)
	s.slowest = max(s.slowest, elapsed)
	if elapsed > period {
		s.late++
	}
	var delay time.Duration
	if !due.IsZero() {
		delay = end.Sub(due)
		s.maxDelay = max(s.maxDelay, delay)
		if delay > period {
			s.missed++
		}
	}
	var wake, ready time.Duration
	if !p.inputDue.IsZero() {
		wake = p.before.Sub(p.inputDue)
		ready = p.verified.Sub(p.inputDue)
	}
	_, err := fmt.Fprintf(s.receipts, "{\"frame\":%d,\"elapsed_ns\":%d,\"wake_ns\":%d,\"ready_ns\":%d,\"input_ns\":%d,\"cell_ns\":%d,\"verify_ns\":%d,\"emit_ns\":%d,\"delivery_ns\":%d,\"receipt\":%q}\n", p.frame, elapsed, wake, ready, p.sent.Sub(p.before), p.received.Sub(p.sent), p.verified.Sub(p.received), end.Sub(start), delay, p.receipt)
	return err
}

// A finite queue for file playout only. No ticks are discarded or retimed.
// Clock zero is the instant the last initial buffer becomes available.
type playout struct {
	free                chan []byte
	ready               chan publication
	start, cancel, done chan struct{}
	err                 error
}

func newPlayout(depth, size int, stage *outputStage) *playout {
	q := &playout{free: make(chan []byte, depth), ready: make(chan publication, depth), start: make(chan struct{}), cancel: make(chan struct{}), done: make(chan struct{})}
	for range depth {
		q.free <- make([]byte, size)
	}
	go q.write(stage)
	return q
}

func (q *playout) write(s *outputStage) {
	defer close(q.done)
	if s.lanes != nil {
		defer playback.Lock()()
	}
	select {
	case <-q.cancel:
		return
	case <-q.start:
	}
	zero := time.Now()
	for {
		select {
		case <-q.cancel:
			return
		case p, ok := <-q.ready:
			if !ok {
				return
			}
			due := zero.Add(frameTime(p.frame, s.fps))
			if q.err = s.emit(p, due); q.err != nil {
				return
			}
			q.free <- p.scratch
		}
	}
}

func frameTime(i, fps int) time.Duration {
	return time.Duration(i/fps)*time.Second + time.Duration(i%fps)*time.Second/time.Duration(fps)
}

func (q *playout) stop() {
	close(q.cancel)
	<-q.done
}

func (q *playout) borrow() ([]byte, error) {
	select {
	case <-q.done:
		return nil, q.err
	case buf := <-q.free:
		return buf, nil
	}
}

func (q *playout) submit(p publication) {
	// An outstanding borrowed buffer guarantees one available queue slot.
	q.ready <- p
	if p.frame+1 == cap(q.ready) {
		close(q.start)
	}
}

func (q *playout) drain() error {
	close(q.ready)
	<-q.done
	return q.err
}
