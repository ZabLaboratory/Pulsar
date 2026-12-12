package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"

	"pulsar.local/trinity/internal/playback"
)

type supervisor struct {
	config
	log         *json.Encoder
	workers     [2]*worker
	generations [2]int
	primary     int
	frame       int64
	history     cache
	pending     *recovery
	noReplay    string
}

func (s *supervisor) journal(slot int) string {
	return filepath.Join(s.dir, fmt.Sprintf("worker-%d-%d.journal", slot, s.generations[slot]))
}

func (s *supervisor) launch(slot int, resumeAt int64) bool {
	s.generations[slot]++
	generation := s.generations[slot]
	w, err := start(s.worker, s.journal(slot), resumeAt, s.restorePath)
	if err != nil {
		s.log.Encode(event{"event": "worker_failed", "frame": s.frame, "slot": slot, "generation": generation, "reason": "start"})
		return false
	}
	s.workers[slot] = w
	s.log.Encode(event{"event": "worker_started", "slot": slot, "pid": w.cmd.Process.Pid, "generation": generation, "frame": s.frame})
	return true
}

func (s *supervisor) failed(slot int, reason string) {
	w := s.workers[slot]
	s.log.Encode(event{"event": "worker_failed", "slot": slot, "pid": w.cmd.Process.Pid, "generation": s.generations[slot], "frame": s.frame, "reason": reason})
	s.workers[slot] = nil
}

func (s *supervisor) divergence(frame int64, phase string) error {
	s.log.Encode(event{"event": "divergence", "frame": frame, "phase": phase})
	return errors.New("responses differ")
}

func (s *supervisor) change(reason string) {
	s.primary = 1 - s.primary
	s.log.Encode(event{"event": "switched", "frame": s.frame, "slot": s.primary, "reason": reason})
}

func (s *supervisor) degraded(slot int, reason string) {
	// No restart is attempted in permanent single-worker operation.
	s.history = cache{}
	s.replayBytes = 0
	s.log.Encode(event{"event": "degraded", "frame": s.frame, "slot": slot, "reason": reason})
}

// Both policies admit only a complete prefix or an eligible checkpoint.
func (s *supervisor) restore(slot int) error {
	if s.noReplay != "" {
		s.degraded(slot, s.noReplay)
		return nil
	}
	start := s.frame - int64(s.history.count)
	mode := "prefix"
	if start != 0 {
		// A suffix has neither the initial route nor all the media
		// to reconstruct the closed journal. Never switch to a cell
		// which silently lost its source of recorded decisions.
		if s.window == 0 || s.restorePath != "" {
			s.degraded(slot, "prefix_unavailable")
			return nil
		}
		if s.history.count != s.window {
			s.degraded(slot, "checkpoint_unavailable")
			return nil
		}
		mode = "checkpoint"
	}
	if s.generations[slot] >= 2 {
		s.degraded(slot, "restart_limit")
		return nil
	}
	deadline := time.Now().Add(s.timeout)
	if s.hot {
		s.beginRecovery(slot, start, mode, deadline)
		return nil
	}
	if !s.launch(slot, start) {
		s.degraded(slot, "restart_failed")
		return nil
	}
	w := s.workers[slot]
	s.log.Encode(event{"event": "replay_started", "slot": slot, "frames": s.history.count, "start_frame": start, "mode": mode})
	for i := start; i < s.frame; i++ {
		item := s.history.at(i)
		if reason := w.exchange(item.request, deadline); reason != "" {
			w.abort()
			s.failed(slot, reason)
			s.degraded(slot, "replay_failed")
			return nil
		}
		// In checkpoint mode the cell warms its source rings during
		// catch-up. Verify every still-pending mix as well as the latest.
		if (start == 0 || i >= s.frame-int64(max(1, s.witness))) && !bytes.Equal(item.reply, w.response) {
			return s.divergence(i, "replay")
		}
	}
	s.log.Encode(event{"event": "restored", "slot": slot, "frames": s.history.count, "start_frame": start, "mode": mode})
	return nil
}

// Keep the two blocking pipe exchanges on the same long-lived threads.
// The supervisor serves one pipe itself. It joins the peer before reusing
// the request, changing workers or acting on a failed exchange.
type exchangeJob struct {
	worker   *worker
	request  []byte
	deadline time.Time
}

type peerLane struct {
	jobs chan exchangeJob
	done chan string
}

func (p peerLane) run(prime bool) {
	defer close(p.done)
	if prime {
		defer playback.Lock()()
	}
	for job := range p.jobs {
		p.done <- job.worker.exchange(job.request, job.deadline)
	}
}

func (s *supervisor) mirror(request []byte, peer peerLane) (int, error) {
	deadline := time.Now().Add(s.timeout)
	var reasons [2]string
	if w := s.workers[1]; w != nil {
		peer.jobs <- exchangeJob{w, request, deadline}
	}
	if w := s.workers[0]; w != nil {
		reasons[0] = w.exchange(request, deadline)
	}
	if s.workers[1] != nil {
		reasons[1] = <-peer.done
	}
	lost := -1
	for slot, reason := range reasons {
		if reason != "" {
			s.workers[slot].abort()
			s.failed(slot, reason)
			lost = slot
		}
	}
	a, b := s.workers[0], s.workers[1]
	if a == nil && b == nil {
		return lost, errors.New("no surviving worker")
	}
	if a != nil && b != nil && !bytes.Equal(a.response, b.response) {
		return lost, s.divergence(s.frame, "live")
	}
	if s.workers[s.primary] == nil {
		s.change("failure")
	} else if s.frame == s.switchAt {
		if s.workers[1-s.primary] != nil {
			s.change("planned")
		} else {
			s.log.Encode(event{"event": "switch_skipped", "frame": s.frame, "reason": "no_standby"})
		}
	}
	return lost, nil
}

func (s *supervisor) serve(input io.Reader, output io.Writer) error {
	if s.hot {
		if _, shared := os.LookupEnv("PULSAR_STUDIO_IO"); shared {
			s.noReplay = "shared_memory"
		} else if s.witness > 1 {
			s.noReplay = "commit_pipeline"
		}
		if s.noReplay != "" {
			s.replayBytes = 0
		}
		defer s.stopRecovery()
	}
	defer func() {
		for _, w := range s.workers {
			if w != nil {
				w.abort()
			}
		}
	}()
	for slot := range s.workers {
		if !s.launch(slot, 0) {
			s.degraded(slot, "start_failed")
		}
	}
	if s.workers[0] == nil && s.workers[1] == nil {
		return errors.New("unable to start workers")
	}
	peer := peerLane{make(chan exchangeJob, 1), make(chan string, 1)}
	go peer.run(s.prime)
	defer func() {
		close(peer.jobs)
		<-peer.done
	}()
	if s.prime {
		defer playback.Lock()()
		// A preparation barrier never enters the replay history, increments
		// a frame counter or changes the slot selected by --switch-at 0.
		probe := []byte("\x06\x00\x00\x00PRIME5")
		deadline := time.Now().Add(s.timeout)
		for _, w := range s.workers {
			if w == nil || w.exchange(probe, deadline) != "" || !bytes.Equal(w.response, probe) {
				return errors.New("cell failed preparation")
			}
		}
		if err := send(output, probe); err != nil {
			return err
		}
	}
	var request []byte
	draining := false
	for {
		p, err := readPacket(input, request)
		if err == io.EOF {
			if err = s.pollRecovery(true); err != nil {
				return err
			}
			return s.finish()
		}
		if err != nil {
			return errors.New("invalid or truncated input packet")
		}
		drain := s.witness > 1 && bytes.HasPrefix(p[4:], []byte("PGD5 "))
		if draining && !drain {
			return errors.New("frame after drain")
		}
		if s.hot && s.noReplay == "" && bytes.HasPrefix(p[4:], []byte("PSM5 ")) {
			s.noReplay = "shared_memory"
			s.history = cache{}
			s.replayBytes = 0
			s.cancelRecovery(s.noReplay)
		}
		if err = s.pollRecovery(false); err != nil {
			return err
		}
		lost, err := s.mirror(p, peer)
		if err != nil {
			return err
		}
		selected := s.workers[s.primary]
		if drain && !bytes.Equal(selected.response, p) {
			return errors.New("unconfirmed journal tail")
		}
		if send(output, selected.response) != nil {
			return errors.New("publication failed")
		}
		if drain {
			if lost != -1 {
				s.degraded(lost, "drain")
			}
			draining = true
			request = p
			continue
		}
		request = s.record(p, selected)
		s.frame++
		if lost != -1 {
			if err = s.restore(lost); err != nil {
				return err
			}
		}
	}
}

func (s *supervisor) finish() error {
	clean := 0
	var invalid bool
	for slot, w := range s.workers {
		if w == nil {
			continue
		}
		if reason := w.finish(s.timeout); reason != "" {
			s.failed(slot, reason)
			invalid = invalid || reason == "extra_output"
		} else {
			clean++
			s.workers[slot] = nil
		}
	}
	if invalid {
		return errors.New("unsolicited worker output")
	}
	if clean == 0 {
		return errors.New("no orderly worker shutdown")
	}
	return nil
}
