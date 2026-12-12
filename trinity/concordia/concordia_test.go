package main

import (
	"bytes"
	"context"
	"database/sql"
	"errors"
	"fmt"
	"io"
	"net"
	"os/exec"
	"path/filepath"
	"testing"
	"time"
)

func must(t *testing.T, e error) {
	t.Helper()
	if e != nil {
		t.Fatal(e)
	}
}
func testConfig() options {
	return options{name: "cam-07", transport: "ts", width: 320, height: 180, fps: 30, codec: "h264", start: "live-keyframe", clients: 2, bind: "127.0.0.1", seconds: 3}
}
func testStore(t *testing.T, n int64) (*store, source) {
	t.Helper()
	s, e := openStore(filepath.Join(t.TempDir(), "show.db"), n, 0)
	must(t, e)
	t.Cleanup(func() { s.Close() })
	c := testConfig()
	r, e := s.register(c.name, "pts", "srt", c.format())
	must(t, e)
	return s, r
}
func fixture(ep int, seq, pts int64) sample {
	return sample{Epoch: ep, Seq: seq, PTS: pts, Track: "video", Payload: []byte{0, 0, 1, 0x65, 0x80}, Duration: 33333, Arrival: nowUS(), Reason: "none"}
}

func TestRegistryReopenAndFormat(t *testing.T) {
	path := filepath.Join(t.TempDir(), "frames.db")
	s, e := openStore(path, 0, 0)
	must(t, e)
	c := testConfig()
	r, e := s.register(c.name, "pts", "srt", c.format())
	must(t, e)
	a := fixture(0, 0, 0)
	must(t, s.put(&r, a, nil))
	if e = s.put(&r, a, nil); !errors.Is(e, duplicate) {
		t.Fatalf("expected duplicate, got %v", e)
	}
	a.Track = "audio"
	must(t, s.put(&r, a, nil))
	must(t, s.Close())
	result, e := runCLI(context.Background(), []string{"--db", path, "frame", "--name", c.name})
	must(t, e)
	if result.(object)["payload_sha256"] != digest(a.Payload) {
		t.Fatal(result)
	}
	s, e = openStore(path, 0, 0)
	must(t, e)
	defer s.Close()
	next, e := s.register(c.name, "pts", "rtmp", c.format())
	must(t, e)
	if next.ID != r.ID || next.Epoch != 1 {
		t.Fatal(next)
	}
	c.codec = "hevc"
	newFormat, e := s.register(c.name, "pts", "rtmp", c.format())
	must(t, e)
	if newFormat.Epoch != 2 || newFormat.Hash == r.Hash {
		t.Fatal(newFormat)
	}
	if e = s.put(&r, fixture(0, 1, 1), nil); e == nil {
		t.Fatal("stale writer")
	}
}
func TestMigrateMVP(t *testing.T) {
	path := filepath.Join(t.TempDir(), "mvp.db")
	old, e := sql.Open("sqlite", path)
	must(t, e)
	_, e = old.Exec(`CREATE TABLE samples(source_id TEXT,epoch INTEGER,media_time_us INTEGER,sequence INTEGER,duration_us INTEGER,format_hash TEXT,discontinuity TEXT,payload BLOB,payload_sha256 TEXT,arrival_wall_us INTEGER,PRIMARY KEY(source_id,epoch,media_time_us));
 CREATE TABLE gaps(id INTEGER PRIMARY KEY, source_id TEXT,epoch INTEGER,after_sequence INTEGER,missing_count INTEGER,media_time_us INTEGER,reason TEXT);`)
	must(t, e)
	raw := []byte("original")
	_, e = old.Exec("INSERT INTO samples VALUES('id',0,0,0,33333,'hash','none',?,?,0)", raw, digest(raw))
	must(t, e)
	must(t, old.Close())
	s, e := openStore(path, 0, 0)
	must(t, e)
	defer s.Close()
	a, e := s.after("id", 0)
	must(t, e)
	if a.Track != "video" || !bytes.Equal(a.Payload, raw) || a.DTS != nil {
		t.Fatal(a)
	}
}
func TestEvictedPrefixCannotHideHole(t *testing.T) {
	s, r := testStore(t, 3)
	for _, seq := range []int64{0, 1, 3, 4} {
		must(t, s.put(&r, fixture(0, seq, seq*33333), nil))
	}
	check := func(want int64) {
		t.Helper()
		v, e := s.inspect(r.Name, false)
		must(t, e)
		if v["unexplained_holes"] != want {
			t.Fatalf("want %d: %+v", want, v)
		}
	}
	check(1)
	for _, g := range []gap{{0, -1, 1, 0, "eviction", "video", r.ID}, {0, 1, 1, 0, "sequence_skip", "audio", r.ID}, {1, 1, 1, 0, "sequence_skip", "video", r.ID}, {0, -1, 1000, 0, "backpressure_drop", "video", r.ID}} {
		must(t, addGap(s, g))
	}
	check(1)
	must(t, addGap(s, gap{0, 1, 1, 0, "sequence_skip", "video", r.ID}))
	check(0)
	_, e := s.Exec("DELETE FROM samples WHERE sequence=4")
	must(t, e)
	check(1)
	_, e = s.Exec("UPDATE samples SET payload=x'11' WHERE sequence=3")
	must(t, e)
	v, e := s.inspect(r.Name, false)
	must(t, e)
	if v["hash_failures"] != int64(1) || v["integrity_ok"] != false {
		t.Fatal(v)
	}
}
func TestAnnexB(t *testing.T) {
	for _, tc := range []struct {
		codec string
		p     []byte
		want  bool
	}{
		{"h264", []byte{0, 0, 1, 0x67, 0x80}, false}, {"h264", []byte{0, 0, 1, 0x65, 0x80}, true},
		{"hevc", []byte{0, 0, 0, 1, 40, 1, 0x80}, true}, {"hevc", []byte{0, 0, 1, 42, 1, 0x80}, true},
		{"hevc", []byte{0, 0, 1, 64, 1, 0x80}, false}, {"hevc", []byte{0, 0, 1, 40, 0, 0x80}, false},
		{"hevc", []byte{0, 0, 1, 0x65, 0x80}, false}, {"h264", []byte{0, 0, 1}, false},
	} {
		if randomAccess(tc.codec, tc.p) != tc.want {
			t.Fatal(tc)
		}
	}
}
func connect(t *testing.T, r *relay) net.Conn {
	t.Helper()
	conn, e := net.DialTimeout("tcp", r.Addr().String(), time.Second)
	must(t, e)
	t.Cleanup(func() { conn.Close() })
	must(t, conn.SetDeadline(time.Now().Add(5*time.Second)))
	var tables [376]byte
	_, e = io.ReadFull(conn, tables[:])
	must(t, e)
	if tables[0] != 71 || tables[188] != 71 {
		t.Fatal("no tables")
	}
	return conn
}
func TestTwoClientsEpochReset(t *testing.T) {
	s, ref := testStore(t, 0)
	r, e := startRelay(s, ref, testConfig(), "127.0.0.1:0")
	must(t, e)
	a, b := connect(t, r), connect(t, r)
	extra, e := net.Dial("tcp", r.Addr().String())
	must(t, e)
	defer extra.Close()
	extra.SetReadDeadline(time.Now().Add(time.Second))
	if _, e = extra.Read(make([]byte, 1)); e == nil {
		t.Fatal("third client admitted")
	}
	must(t, s.put(&ref, fixture(0, 0, 60000000), nil))
	start := fixture(1, 0, 0)
	start.Reason = "resync"
	must(t, s.put(&ref, start, nil))
	must(t, s.put(&ref, fixture(1, 1, 33333), nil))
	stats := r.finish(2 * time.Second)
	if stats["forwarded_video"] != 6 || stats["epoch_transitions"] != 2 || stats["clients_drained"] != 2 || stats["clients_refused"] != 1 {
		t.Fatalf("%+v", stats)
	}
	first, e := io.ReadAll(a)
	must(t, e)
	second, e := io.ReadAll(b)
	must(t, e)
	if !bytes.Equal(first, second) || len(first) != 5*188 {
		t.Fatalf("unequal or incomplete TS: %d %d", len(first), len(second))
	}
}
func TestEpochStartsWithAudio(t *testing.T) {
	var j joinState
	j.accept(fixture(0, 0, 60000000), "live-keyframe", "h264")
	a := fixture(1, 0, 0)
	a.Track = "audio"
	if change, ok := j.accept(a, "live-keyframe", "h264"); !change || ok {
		t.Fatal("bad audio join")
	}
	if _, ok := j.accept(fixture(1, 0, 1), "live-keyframe", "h264"); !ok {
		t.Fatal("stale threshold")
	}
}
func TestGeneratedCodecJoinAndDecode(t *testing.T) {
	if _, e := exec.LookPath("ffmpeg"); e != nil {
		t.Skip("FFmpeg unavailable")
	}
	for _, codec := range []string{"h264", "hevc"} {
		t.Run(codec, func(t *testing.T) {
			encoder := "libx264"
			if codec == "hevc" {
				encoder = "libx265"
			}
			args := []string{"-v", "error", "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=0.4", "-c:v", encoder, "-threads", "1"}
			if codec == "hevc" {
				args = append(args, "-x265-params", "pools=1:frame-threads=1:log-level=error:info=0")
			}
			raw, e := exec.Command("ffmpeg", append(args, "-f", "mpegts", "pipe:1")...).Output()
			must(t, e)
			cfg := testConfig()
			cfg.codec = codec
			s, ref := testStore(t, 0)
			ref, e = s.register(cfg.name, "pts", "ts", cfg.format())
			must(t, e)
			g := gateway{db: s, ref: ref, cfg: cfg, per: map[string]*counts{"video": {}}, tracks: map[string]*trackState{}, stats: map[string]int{}}
			r, e := startRelay(s, ref, cfg, "127.0.0.1:0")
			must(t, e)
			a, b := connect(t, r), connect(t, r)
			p := parser{codec: codec, emit: g.accept, lost: g.loss}
			must(t, p.read(bytes.NewReader(raw)))
			stats := r.finish(time.Second * 3)
			if g.stats["epoch_bumps"] != 0 || stats["forwarded_video"] != 24 {
				t.Fatalf("%+v %+v", g.stats, stats)
			}
			out, e := io.ReadAll(a)
			must(t, e)
			out2, e := io.ReadAll(b)
			must(t, e)
			if !bytes.Equal(out, out2) {
				t.Fatal("wire data differs")
			}
			cmd := exec.Command("ffmpeg", "-v", "error", "-xerror", "-f", "mpegts", "-i", "pipe:0", "-map", "0:v", "-f", "rawvideo", "-pix_fmt", "yuv420p", "pipe:1")
			cmd.Stdin = bytes.NewReader(out)
			frames, e := cmd.Output()
			if e != nil {
				t.Fatalf("decode: %s", e.(*exec.ExitError).Stderr)
			}
			if len(frames) != 12*320*180*3/2 {
				t.Fatalf("decoded %d bytes", len(frames))
			}
			t.Logf("%s 12 decoded frames per identical TCP stream, %d bytes", codec, len(out))
		})
	}
}
func TestBounds(t *testing.T) {
	for _, arg := range [][]string{{"--name", "../oops"}, {"--codec", "vp9"}, {"--bind", "0.0.0.0"}, {"--fps", "0"}, {"--max-clients", "65"}, {"--seconds", "NaN"}} {
		_, e := runCLI(context.Background(), append([]string{"--db", ":memory:", "relay-ts", "--name", "x", "--egress-port", "5678"}, arg...))
		if e == nil {
			t.Fatal(fmt.Sprint(arg))
		}
	}
}
func TestDeclaredCodecAndClockWrap(t *testing.T) {
	m := mux{codec: "hevc", audio: true}
	p := parser{codec: "h264"}
	if e := p.read(bytes.NewReader(m.tables())); e == nil {
		t.Fatal("mismatched PMT accepted")
	}
	if v := unwrap(3, tsWrap-10); v != tsWrap+3 {
		t.Fatal(v)
	}
	for _, v := range []int64{0, 1, 1000, tsWrap - 1} {
		if parseStamp(stamp(3, v)) != v || usTicks(ticksUS(v)) != v {
			t.Fatal(v)
		}
	}
}
func TestGatewaySkipDuplicateRegression(t *testing.T) {
	s, ref := testStore(t, 0)
	g := gateway{db: s, ref: ref, cfg: testConfig(), per: map[string]*counts{"video": {}}, tracks: map[string]*trackState{}, stats: map[string]int{}}
	for _, pts := range []int64{0, 33333, 99999, 99999, 0, 33333} {
		must(t, g.accept(fixture(0, 0, pts)))
	}
	if g.stats["stored"] != 5 || g.stats["dropped_duplicate"] != 1 || g.stats["epoch_bumps"] != 1 {
		t.Fatal(g.stats)
	}
	data, e := s.inspect(ref.Name, false)
	must(t, e)
	if data["integrity_ok"] != true || data["unknown_discontinuities"] != int64(1) || data["reported_losses"] != int64(2) {
		t.Fatal(data)
	}
}
