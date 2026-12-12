package main

import (
	"bytes"
	"context"
	"slices"
	"sync/atomic"
	"time"
)

// The private candidate cannot enter workers until it has verified every
// published reply through the preceding tick. Only the supervisor logs,
// mutates the live cache or forwards bytes to the caller.
type recovery struct {
	slot     int
	first    int64
	mode     string
	used     int64
	tail     chan entry
	done     chan replayResult
	started  chan int
	verified atomic.Int64 // next frame after the last complete exchange
	cancel   context.CancelFunc
	discard  bool
}

type replayResult struct {
	worker *worker
	reason string
}

func (s *supervisor) beginRecovery(slot int, first int64, mode string, deadline time.Time) {
	ctx, cancel := context.WithCancel(context.Background())
	r := &recovery{
		slot: slot, first: first, mode: mode, used: s.history.used,
		tail: make(chan entry, 64), done: make(chan replayResult, 1),
		started: make(chan int, 1), cancel: cancel,
	}
	s.pending = r
	s.generations[slot]++
	s.log.Encode(event{"event": "replay_started", "slot": slot, "frames": s.history.count,
		"start_frame": first, "mode": mode, "background": true})
	// Freeze only the descriptors. record prevents reuse of their backing
	// arrays and charges new packets against the same budget.
	h := s.history
	h.slots = slices.Clone(h.slots)
	go r.run(ctx, s.worker, s.journal(slot), s.restorePath, deadline, h, s.frame)
}

func (r *recovery) run(ctx context.Context, exe, journal, source string, deadline time.Time, h cache, end int64) {
	w, err := start(exe, journal, r.first, source)
	if err != nil {
		r.done <- replayResult{nil, "start"}
		return
	}
	r.started <- w.cmd.Process.Pid
	stop := context.AfterFunc(ctx, func() { w.cmd.Process.Kill() })
	// A checkpoint's earlier replies warm the ring. Hot operation with
	// multiple pending commits is excluded before this path.
	verifyFrom := int64(0)
	if r.first != 0 {
		verifyFrom = end - 1
	}
	r.verified.Store(r.first)
	for i := r.first; ; i++ {
		var item entry
		if i < end {
			item = *h.at(i)
		} else {
			var ok bool
			item, ok = <-r.tail
			if !ok {
				stop()
				if ctx.Err() != nil {
					w.abort()
					r.done <- replayResult{nil, "cancelled"}
					return
				}
				r.done <- replayResult{w, ""}
				return
			}
		}
		reason := w.exchange(item.request, deadline)
		if reason == "" && i >= verifyFrom && !bytes.Equal(item.reply, w.response) {
			reason = "divergence"
		}
		if reason != "" {
			stop()
			w.abort()
			r.done <- replayResult{nil, reason}
			return
		}
		r.verified.Store(i + 1)
	}
}

// A full queue or a budget overrun permanently retires the candidate.
// Cancellation never waits on the child's pipes on the publication path.
func (s *supervisor) cancelRecovery(reason string) {
	if r := s.pending; r != nil && !r.discard {
		r.discard = true
		r.cancel()
		close(r.tail)
		s.degraded(r.slot, reason)
	}
}

func (s *supervisor) record(p []byte, selected *worker) []byte {
	r := s.pending
	if r == nil || r.discard {
		return s.remember(p, selected)
	}
	size := int64(len(p) + len(selected.response))
	if r.used+size > s.replayBytes || s.frame-r.first >= maxFrames {
		s.cancelRecovery("replay_limit")
		return p
	}
	r.used += size
	s.remember(p, selected)
	selected.response = nil
	select {
	case r.tail <- *s.history.at(s.frame):
	default:
		s.cancelRecovery("replay_backlog")
	}
	return nil
}

// Live polls only join a successful candidate after the final exchange
// has acknowledged this exact boundary. EOF may wait for outstanding I/O
// up to the original replay deadline so it cannot hide a mismatch.
func (s *supervisor) pollRecovery(eof bool) error {
	r := s.pending
	if r == nil {
		return nil
	}
	var result replayResult
	if !r.discard && (eof || r.verified.Load() == s.frame) {
		close(r.tail)
		result = <-r.done
	} else {
		select {
		case result = <-r.done:
		default:
			s.reportStart(r)
			return nil
		}
	}
	s.reportStart(r)
	s.pending = nil
	r.cancel()
	if result.reason == "divergence" {
		return s.divergence(r.verified.Load(), "replay")
	}
	if r.discard {
		if result.worker != nil {
			result.worker.abort()
		}
		return nil
	}
	if result.reason != "" {
		s.log.Encode(event{"event": "worker_failed", "slot": r.slot, "generation": s.generations[r.slot],
			"frame": r.verified.Load(), "reason": result.reason})
		s.degraded(r.slot, "replay_failed")
		return nil
	}
	s.workers[r.slot] = result.worker
	s.log.Encode(event{"event": "restored", "slot": r.slot, "frames": s.frame - r.first,
		"start_frame": r.first, "mode": r.mode, "background": true})
	return nil
}

func (s *supervisor) reportStart(r *recovery) {
	select {
	case pid := <-r.started:
		s.log.Encode(event{"event": "worker_started", "slot": r.slot, "pid": pid, "generation": s.generations[r.slot], "frame": s.frame})
	default:
	}
}

func (s *supervisor) stopRecovery() {
	if r := s.pending; r != nil {
		if !r.discard {
			r.cancel()
			close(r.tail)
		}
		if result := <-r.done; result.worker != nil {
			result.worker.abort()
		}
	}
}
