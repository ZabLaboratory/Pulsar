package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
	"time"
)

type gatedWriter struct {
	bytes.Buffer
	path string
}

func (w *gatedWriter) Write(p []byte) (int, error) {
	n, err := w.Buffer.Write(p)
	// The replacement cannot answer its first replay request before the
	// survivor alone has delivered five complete responses to the caller.
	if w.Len() == 5*36 {
		err = os.WriteFile(w.path, nil, 0600)
	}
	return n, err
}

func TestHotSurvivorDuringRecovery(t *testing.T) {
	for _, window := range []string{"0", "1"} {
		command := append(args(t, "gated"), "--hot-failover", "--switch-at", "3", "--checkpoint-window", window)
		in, want := fixture([]byte{1}, []byte{2}, []byte{3}, []byte{4}, []byte{5})
		if window == "0" {
			path := filepath.Join(t.TempDir(), "closed")
			if err := os.WriteFile(path, []byte("fixed"), 0600); err != nil {
				t.Fatal(err)
			}
			t.Setenv("TWIN_TEST_RESTORE", path)
			command = append(command, "--restore", path)
		} else {
			t.Setenv("TWIN_TEST_RESTORE", "")
		}
		out := &gatedWriter{path: filepath.Join(command[3], "release")}
		var diag bytes.Buffer
		code := run(command, bytes.NewReader(in), out, &diag)
		if !bytes.Equal(out.Bytes(), want) || find(t, records(t, &diag), "switch_skipped").Frame != 3 {
			t.Fatal(&diag)
		}
		if window == "1" {
			// This fixture has prefix-dependent state. A suffix alone
			// must diverge at the checkpoint witness.
			if code != 1 || find(t, records(t, &diag), "divergence").Frame != 1 {
				t.Fatal(&diag)
			}
			continue
		}
		if code != 0 || find(t, records(t, &diag), "restored").Frames != 5 {
			t.Fatal(&diag)
		}
		for _, name := range []string{"worker-1-1.journal", "worker-0-2.journal"} {
			data, err := os.ReadFile(filepath.Join(command[3], name))
			if err != nil || !bytes.Equal(data, want) {
				t.Fatalf("%s: %v", name, err)
			}
		}
	}
}

func TestHotAdmissionBeforeNextTick(t *testing.T) {
	command := append(args(t, "normal"), "--hot-failover", "--switch-at", "1")
	c, err := parse(command)
	if err != nil {
		t.Fatal(err)
	}
	if err := os.Mkdir(c.dir, 0700); err != nil {
		t.Fatal(err)
	}
	var diag bytes.Buffer
	s := supervisor{config: c, log: json.NewEncoder(&diag), frame: 1, primary: 1, generations: [2]int{1, 1}}
	in, want := fixture([]byte("original"))
	s.history = cache{slots: []entry{{in, want}}, count: 1, used: int64(len(in) + len(want))}
	defer s.stopRecovery()
	if err := s.restore(0); err != nil {
		t.Fatal(err)
	}
	deadline := time.Now().Add(c.timeout)
	for s.pending != nil && time.Now().Before(deadline) {
		if err := s.pollRecovery(false); err != nil {
			t.Fatal(err)
		}
		time.Sleep(time.Millisecond)
	}
	if s.workers[0] == nil {
		t.Fatal(&diag)
	}
	defer s.workers[0].abort()
	_, both := fixture([]byte("original"), []byte("live"))
	if s.workers[0].exchange(packet([]byte("live")), time.Now().Add(c.timeout)) != "" ||
		!bytes.Equal(s.workers[0].response, both[len(want):]) {
		t.Fatal("candidate did not resume at the next state")
	}
}

func TestHotLossBeforeAdmission(t *testing.T) {
	command := append(args(t, "gated-loss"), "--hot-failover")
	in, want := fixture(nil, nil, nil)
	var out, diag bytes.Buffer
	if run(command, bytes.NewReader(in), &out, &diag) != 1 || !bytes.Equal(out.Bytes(), want[:72]) ||
		find(t, records(t, &diag), "error").Reason != "no surviving worker" || bytes.Contains(diag.Bytes(), []byte("restored")) {
		t.Fatal(&diag)
	}
}

func TestHotTicketsAndDrain(t *testing.T) {
	for _, tc := range []struct{ first, reason string }{
		{"PSM5 1", "shared_memory"}, {"PSM5 2", "drain"},
	} {
		t.Setenv("PULSAR_STUDIO_IO", "fixture")
		command := append(args(t, "tickets"), "--prime", "--hot-failover", "--checkpoint-window", "3", "--witness", "2")
		var in []byte
		for _, msg := range []string{"PSM5 0", tc.first, "PGD5 0", "PGD5 1"} {
			in = append(in, packet([]byte(msg))...)
		}
		var out, diag bytes.Buffer
		if run(command, bytes.NewReader(in), &out, &diag) != 0 || !bytes.Equal(out.Bytes(), append(packet([]byte("PRIME5")), in...)) {
			t.Fatal(&diag)
		}
		events := records(t, &diag)
		if find(t, events, "degraded").Reason != tc.reason || find(t, events, "complete").Published != 2 || bytes.Contains(diag.Bytes(), []byte("replay_started")) {
			t.Fatal(&diag)
		}
	}
}

func TestHotRecoveryLimits(t *testing.T) {
	for _, tc := range []struct {
		count, size int
		reason      string
	}{
		{3, 1 << 20, "replay_limit"}, {68, 0, "replay_backlog"},
	} {
		command := append(args(t, "gated"), "--hot-failover", "--replay-mib", "1")
		data := make([][]byte, tc.count)
		data[2] = make([]byte, tc.size)
		in, want := fixture(data...)
		var out, diag bytes.Buffer
		if run(command, bytes.NewReader(in), &out, &diag) != 0 || !bytes.Equal(out.Bytes(), want) ||
			find(t, records(t, &diag), "degraded").Reason != tc.reason || bytes.Contains(diag.Bytes(), []byte("restored")) {
			t.Fatal(&diag)
		}
	}
}

func TestHotRejectsWrongSurvivorConfirmation(t *testing.T) {
	command := append(args(t, "bad-ticket"), "--hot-failover", "--checkpoint-window", "2", "--witness", "2")
	want := append(packet([]byte("PSM5 0")), packet([]byte("PSM5 1"))...)
	in := append(bytes.Clone(want), packet([]byte("PGD5 0"))...)
	var out, diag bytes.Buffer
	if run(command, bytes.NewReader(in), &out, &diag) != 1 || !bytes.Equal(out.Bytes(), want) ||
		find(t, records(t, &diag), "error").Reason != "unconfirmed journal tail" {
		t.Fatal(&diag)
	}
}

func TestHotReplayDeadline(t *testing.T) {
	command := append(args(t, "replay-stall"), "--hot-failover", "--timeout-ms", "600")
	in, want := fixture(nil, nil, nil, nil)
	var out, diag bytes.Buffer
	if run(command, bytes.NewReader(in), &out, &diag) != 0 || !bytes.Equal(out.Bytes(), want) ||
		find(t, records(t, &diag), "degraded").Reason != "replay_failed" || !bytes.Contains(diag.Bytes(), []byte("timeout")) {
		t.Fatal(&diag)
	}
}
