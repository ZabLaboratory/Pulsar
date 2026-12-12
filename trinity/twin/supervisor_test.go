package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

// Run this test executable as an actual stateful child. A response depends
// on every previous request. The private journal records each reply.
func TestMain(m *testing.M) {
	if (len(os.Args) == 3 || len(os.Args) == 5) && os.Args[1] == "--journal" && os.Getenv("TWIN_TEST") != "" {
		os.Exit(engine(os.Args[2], os.Getenv("TWIN_TEST")))
	}
	os.Exit(m.Run())
}

func packet(data []byte) []byte {
	p := binary.LittleEndian.AppendUint32(nil, uint32(len(data)))
	return append(p, data...)
}

func engine(path, mode string) int {
	if !filepath.IsAbs(path) {
		return 9
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if err != nil {
		return 10
	}
	defer f.Close()
	fmt.Fprintln(os.Stderr, "child-private-diagnostic")
	name := filepath.Base(path)
	first := name == "worker-0-1.journal"
	replacement := name == "worker-0-2.journal"
	resume := 0
	if expected := os.Getenv("TWIN_TEST_RESTORE"); expected != "" {
		if len(os.Args) != 5 || os.Args[3] != "--restore" || os.Args[4] != expected {
			return 19
		}
	} else if len(os.Args) == 5 {
		resume, err = strconv.Atoi(os.Args[4])
		if os.Args[3] != "--resume-at" || !replacement || err != nil || resume <= 0 || mode == "window-reject" {
			return 16
		}
	}
	if mode == "blocked-write" && first {
		time.Sleep(10 * time.Second)
	}
	var state []byte
	for i := 0; ; i++ {
		p, err := readPacket(os.Stdin, nil)
		if err == io.EOF {
			if mode == "trailing" && first {
				os.Stdout.Write(packet(nil))
			}
			if mode == "shutdown" && first {
				time.Sleep(10 * time.Second)
			}
			return 0
		}
		if err != nil {
			return 11
		}
		if mode == "tickets" || mode == "bad-ticket" {
			if first && (string(p[4:]) == "PSM5 1" || string(p[4:]) == "PGD5 0") {
				return 20
			}
			if mode == "bad-ticket" && string(p[4:]) == "PGD5 0" {
				p = packet([]byte("PGD5 1"))
			}
			if send(os.Stdout, p) != nil {
				return 21
			}
			continue
		}
		if mode == "gated" || mode == "gated-loss" {
			if first && i == 1 {
				return 22
			}
			if mode == "gated-loss" && name == "worker-1-1.journal" && i == 2 {
				return 23
			}
			if replacement && i == 0 {
				for {
					if _, err := os.Stat(filepath.Join(filepath.Dir(path), "release")); err == nil {
						break
					}
					time.Sleep(time.Millisecond)
				}
			}
		}
		if mode == "both" || (i == 1 && ((first && (mode == "crash" || mode == "replay-mismatch" || mode == "replay-stall")) || (name == "worker-1-1.journal" && mode == "standby"))) {
			os.Stdout.Write([]byte{1, 0})
			return 12
		}
		if mode == "repeat" && ((first && i == 1) || (replacement && i == 2)) {
			return 13
		}
		if (mode == "blocked-read" && first) || (mode == "replay-stall" && replacement) {
			time.Sleep(10 * time.Second)
		}
		if mode == "oversize" && first {
			os.Stdout.Write(binary.LittleEndian.AppendUint32(nil, maxPayload+1))
			return 14
		}
		if strings.HasPrefix(mode, "window") {
			if int(binary.LittleEndian.Uint32(p[4:])) != resume+i {
				return 17
			}
			if first && i == 10 {
				return 18
			}
			state = nil
		}
		sum := sha256.Sum256(append(state, p...))
		state = sum[:]
		if resume > 0 && ((i == 0 && mode == "window-warm") || (resume+i == 10 && mode == "window-mismatch") || (resume+i == 9 && mode == "window-pending")) {
			state[0] ^= 1
		}
		if (first && mode == "mismatch" && i == 1) || (replacement && mode == "replay-mismatch" && i == 0) {
			state[0] ^= 1
		}
		if send(f, packet(state)) != nil || send(os.Stdout, packet(state)) != nil {
			return 15
		}
	}
}

func fixture(requests ...[]byte) (input, output []byte) {
	var state []byte
	for _, req := range requests {
		p := packet(req)
		input = append(input, p...)
		hash := sha256.Sum256(append(state, p...))
		state = hash[:]
		output = append(output, packet(state)...)
	}
	return
}

func args(t *testing.T, mode string) []string {
	t.Helper()
	t.Setenv("TWIN_TEST", mode)
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	return []string{"--worker", exe, "--work-dir", filepath.Join(t.TempDir(), "private journals")}
}

type record struct {
	Event, Reason, Phase, Mode          string
	Start                               int `json:"start_frame"`
	Frame, Frames, Slot, Pid, Published int
}

func records(t *testing.T, diag *bytes.Buffer) []record {
	t.Helper()
	var result []record
	for _, line := range bytes.Split(bytes.TrimSpace(diag.Bytes()), []byte{'\n'}) {
		var e record
		if json.Unmarshal(line, &e) != nil || e.Event == "" {
			t.Fatalf("invalid event %q", line)
		}
		result = append(result, e)
	}
	return result
}

func find(t *testing.T, events []record, name string) record {
	t.Helper()
	for _, e := range events {
		if e.Event == name {
			return e
		}
	}
	t.Fatalf("missing %q in %+v", name, events)
	return record{}
}

func TestJournalRecovery(t *testing.T) {
	source := filepath.Join(t.TempDir(), "original chain")
	if err := os.WriteFile(source, []byte("fixed"), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("TWIN_TEST_RESTORE", source)
	for _, window := range []int{1, 2} {
		command := append(args(t, "crash"), "--restore", source, "--checkpoint-window", strconv.Itoa(window))
		in, want := fixture([]byte{1}, []byte{2}, []byte{3})
		var out, diag bytes.Buffer
		if run(command, bytes.NewReader(in), &out, &diag) != 0 || !bytes.Equal(out.Bytes(), want) {
			t.Fatalf("window %d: %s", window, &diag)
		}
		events := records(t, &diag)
		if window == 1 {
			if find(t, events, "degraded").Reason != "prefix_unavailable" || bytes.Contains(diag.Bytes(), []byte("replay_started")) {
				t.Fatal("cannot rebuild a closed journal with a partial prefix")
			}
		} else if find(t, events, "restored").Frames != 2 {
			t.Fatal("replacement did not replay both requests")
		}
	}
	for _, bad := range []string{source + ".missing", filepath.Dir(source)} {
		if _, err := parse(append(args(t, "planned"), "--restore", bad)); err == nil {
			t.Fatal("invalid restore file accepted")
		}
	}
}

func TestMirror(t *testing.T) {
	for _, tc := range []struct {
		mode            string
		code, published int
		event, reason   string
		flags           []string
	}{
		{"planned", 0, 4, "switched", "planned", []string{"--switch-at", "1"}},
		{"crash", 0, 4, "restored", "", nil},
		{"standby", 0, 4, "restored", "", nil},
		{"repeat", 0, 4, "degraded", "restart_limit", nil},
		{"oversize", 0, 4, "worker_failed", "transport", nil},
		{"crash", 0, 4, "degraded", "prefix_unavailable", []string{"--replay-mib", "0"}},
		{"blocked-read", 0, 4, "worker_failed", "timeout", []string{"--timeout-ms", "600"}},
		{"blocked-write", 0, 4, "worker_failed", "timeout", []string{"--timeout-ms", "600"}},
		{"replay-stall", 0, 4, "degraded", "replay_failed", []string{"--timeout-ms", "600"}},
		{"mismatch", 1, 1, "divergence", "", nil},
		{"replay-mismatch", 1, 2, "divergence", "", nil},
		{"both", 1, 0, "error", "no surviving worker", nil},
		{"trailing", 1, 4, "error", "unsolicited worker output", nil},
		{"shutdown", 0, 4, "worker_failed", "timeout", []string{"--timeout-ms", "600"}},
	} {
		t.Run(tc.mode, func(t *testing.T) {
			commands := args(t, tc.mode)
			in, want := fixture(bytes.Repeat([]byte{0, 255, 10, 13}, 1<<16), nil, []byte("third"), []byte{0})
			var out, diag bytes.Buffer
			start := time.Now()
			code := run(append(commands, tc.flags...), bytes.NewReader(in), &out, &diag)
			if time.Since(start) > 6*time.Second {
				t.Errorf("deadline missed")
			}
			if code != tc.code || !bytes.Equal(out.Bytes(), want[:tc.published*36]) {
				t.Fatalf("exit %d, output %d bytes, diagnostics %s", code, out.Len(), &diag)
			}
			events := records(t, &diag)
			e := find(t, events, tc.event)
			if e.Reason != tc.reason {
				t.Fatalf("event %+v", e)
			}
			if e.Event == "restored" && e.Frames != 2 {
				t.Fatalf("unexpected replay %+v", e)
			}
			if tc.mode == "planned" && (e.Frame != 1 || e.Slot != 1) {
				t.Fatalf("bad switch %+v", e)
			}
			if tc.mode == "replay-mismatch" && (e.Phase != "replay" || e.Frame != 0) {
				t.Fatalf("prefix unchecked %+v", e)
			}
			if code == 0 && find(t, events, "complete").Published != tc.published {
				t.Fatal("wrong publication count")
			}
		})
	}
}

type hookWriter struct {
	bytes.Buffer
	first func()
}

func (w *hookWriter) Write(b []byte) (int, error) {
	n, err := w.Buffer.Write(b)
	if w.first != nil {
		w.first()
		w.first = nil
	}
	return n, err
}

func TestExternalKill(t *testing.T) {
	in, want := fixture([]byte("abcd"), nil, []byte{17, 26, 10}, []byte("tail"))
	commands := args(t, "normal")
	var diag bytes.Buffer
	out := &hookWriter{first: func() {
		e := find(t, records(t, &diag), "worker_started")
		if e.Pid <= 0 || e.Slot != 0 {
			t.Fatal(e)
		}
		p, err := os.FindProcess(e.Pid)
		if err != nil {
			t.Fatal(err)
		}
		defer p.Release()
		if err = p.Kill(); err != nil {
			t.Fatal(err)
		}
	}}
	if run(commands, bytes.NewReader(in), out, &diag) != 0 || !bytes.Equal(out.Bytes(), want) {
		t.Fatalf("output %x, events %s", out.Bytes(), &diag)
	}
	events := records(t, &diag)
	if e := find(t, events, "switched"); e.Frame != 1 || e.Slot != 1 || e.Reason != "failure" {
		t.Fatal(e)
	}
	if e := find(t, events, "restored"); e.Frames != 2 || e.Slot != 0 {
		t.Fatal(e)
	}
	for _, name := range []string{"worker-0-2.journal", "worker-1-1.journal"} {
		data, err := os.ReadFile(filepath.Join(commands[3], name))
		if err != nil || !bytes.Equal(data, want) {
			t.Fatalf("invalid journal %s: %v", name, err)
		}
	}
}

func TestPrefixLimit(t *testing.T) {
	commands := append(args(t, "crash"), "--replay-mib", "1", "--switch-at", "3")
	in, want := fixture(make([]byte, 1<<20), nil, nil, nil)
	var out, diag bytes.Buffer
	if run(commands, bytes.NewReader(in), &out, &diag) != 0 || !bytes.Equal(out.Bytes(), want) {
		t.Fatal(&diag)
	}
	events := records(t, &diag)
	find(t, events, "replay_disabled")
	find(t, events, "switch_skipped")
	if find(t, events, "degraded").Reason != "prefix_unavailable" {
		t.Fatal(&diag)
	}
	for _, e := range events {
		if e.Event == "replay_started" {
			t.Fatal("partial prefix replayed")
		}
	}
}

func TestRejectMalformedInput(t *testing.T) {
	for _, in := range [][]byte{{1}, {1, 0, 0, 0}, {2, 0, 0, 0, 1}, binary.LittleEndian.AppendUint32(nil, maxPayload+1)} {
		var out, diag bytes.Buffer
		if run(args(t, "normal"), bytes.NewReader(in), &out, &diag) != 1 || out.Len() != 0 {
			t.Fatal(&diag)
		}
		find(t, records(t, &diag), "error")
	}
}

func TestArgumentsAndIsolation(t *testing.T) {
	commands := args(t, "normal")
	for _, bad := range [][]string{{"--timeout-ms", "0"}, {"--timeout-ms", "9223372036854775807"}, {"--replay-mib", "4097"}, {"--switch-at", "-2"}, {"--checkpoint-window", "65537"}, {"--checkpoint-window", "-1"}, {"--foo"}} {
		if _, err := parse(append(commands, bad...)); err == nil {
			t.Fatal(bad)
		}
	}
	if err := os.Mkdir(commands[3], 0700); err != nil {
		t.Fatal(err)
	}
	var out, diag bytes.Buffer
	if run(commands, bytes.NewReader(nil), &out, &diag) != 2 || out.Len() != 0 {
		t.Fatal(&diag)
	}
	if len(records(t, &diag)) != 1 {
		t.Fatal(&diag)
	}
}

func TestCacheBounds(t *testing.T) {
	var diag bytes.Buffer
	s := supervisor{config: config{replayBytes: 8}, log: json.NewEncoder(&diag)}
	w := &worker{response: make([]byte, 4, 4096)}
	if s.remember(packet(nil), w) != nil || s.history.count != 1 || cap(s.history.at(0).reply) >= 4096 {
		t.Fatal("exact fit or scratch buffer retention")
	}
	w.response = packet(nil)
	if s.remember(packet(nil), w) == nil || s.history.slots != nil {
		t.Fatal("prefix retained after overflow")
	}
	s.replayBytes = 1 << 20
	s.history = cache{count: maxFrames}
	if s.remember(packet(nil), w) == nil || s.history.slots != nil {
		t.Fatal("frame limit ignored")
	}
}

type shortOutput struct{ calls int }

func (w *shortOutput) Write(p []byte) (int, error) {
	w.calls++
	return len(p) - 1, nil
}

func TestNoRetryOnShortPublication(t *testing.T) {
	var diag bytes.Buffer
	var out shortOutput
	in, _ := fixture(nil, nil)
	if run(args(t, "normal"), bytes.NewReader(in), &out, &diag) != 1 || out.calls != 1 ||
		find(t, records(t, &diag), "error").Reason != "publication failed" {
		t.Fatal(&diag)
	}
}

func TestMissingWorker(t *testing.T) {
	commands := args(t, "normal")
	commands[1] = filepath.Join(t.TempDir(), "missing.exe")
	var diag, out bytes.Buffer
	if run(commands, bytes.NewReader(nil), &out, &diag) != 1 || out.Len() != 0 ||
		find(t, records(t, &diag), "error").Reason != "unable to start workers" {
		t.Fatal(&diag)
	}
}
func TestCheckpointWindow(t *testing.T) {
	for _, tc := range []struct {
		mode     string
		window   int
		large    int
		expected string
		code     int
	}{
		{"window-normal", 1, -1, "restored", 0},
		{"window-warm", 3, -1, "restored", 0},
		{"window-reject", 3, -1, "replay_failed", 0},
		{"window-mismatch", 3, -1, "divergence", 1},
		{"window-pending", 3, -1, "divergence", 1},
		{"window-too-big", 3, 9, "checkpoint_unavailable", 0},
		{"window-refill", 3, 7, "restored", 0},
		{"window-prefix", 12, -1, "restored", 0},
	} {
		t.Run(tc.mode, func(t *testing.T) {
			commands := append(args(t, tc.mode), "--checkpoint-window", strconv.Itoa(tc.window), "--replay-mib", "1")
			mismatch := 10
			if tc.mode == "window-pending" {
				commands = append(commands, "--witness", "2")
				mismatch = 9
			}
			var input, want []byte
			for i := 0; i < 16; i++ {
				data := binary.LittleEndian.AppendUint32(nil, uint32(i))
				if i == tc.large {
					data = append(data, make([]byte, 1<<20)...)
				}
				p := packet(data)
				input = append(input, p...)
				sum := sha256.Sum256(p)
				if i <= 10 || tc.code == 0 {
					want = append(want, packet(sum[:])...)
				}
			}
			var out, diag bytes.Buffer
			if run(commands, bytes.NewReader(input), &out, &diag) != tc.code || !bytes.Equal(out.Bytes(), want) {
				t.Fatalf("published %d bytes: %s", out.Len(), &diag)
			}
			events := records(t, &diag)
			if tc.expected == "restored" {
				e := find(t, events, "restored")
				count := min(tc.window, 11)
				if e.Frames != count || e.Start != 11-count || (e.Mode == "checkpoint") != (e.Start != 0) {
					t.Fatal(&diag)
				}
				return
			}
			for _, e := range events {
				if e.Event == "restored" || (tc.expected == "checkpoint_unavailable" && e.Event == "replay_started") {
					t.Fatal(&diag)
				}
			}
			if tc.expected == "divergence" {
				if e := find(t, events, "divergence"); e.Phase != "replay" || e.Frame != mismatch {
					t.Fatal(&diag)
				}
			} else if find(t, events, "degraded").Reason != tc.expected {
				t.Fatal(&diag)
			}
		})
	}
}
