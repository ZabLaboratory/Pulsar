package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

var flvHeader = []byte{'F', 'L', 'V', 1, 5, 0, 0, 0, 9, 0, 0, 0, 0}

func writeFLVPacket(buffer *bytes.Buffer, m message) {
	buffer.Write(be.AppendUint32(nil, uint32(m.kind)<<24|uint32(len(m.data))))
	buffer.Write(be.AppendUint32(nil, m.ts<<8|m.ts>>24))
	buffer.Write([]byte{0, 0, 0})
	buffer.Write(m.data)
	buffer.Write(be.AppendUint32(nil, uint32(len(m.data)+11)))
}

func fixtureMedia(t *testing.T, p []byte) []message {
	t.Helper()
	if len(p) < len(flvHeader) || string(p[:3]) != "FLV" {
		t.Fatal("invalid fixture header")
	}
	var messages []message
	for p = p[len(flvHeader):]; len(p) > 0; {
		if len(p) < 15 {
			t.Fatal("truncated FLV tag")
		}
		size := int(read24(p[1:]))
		if 15+size > len(p) {
			t.Fatal("truncated FLV payload")
		}
		body := p[11 : 11+size]
		if (p[0] == audio || p[0] == video) && len(body) >= 2 && body[1] < 2 {
			messages = append(messages, message{kind: p[0], ts: read24(p[4:]) | uint32(p[7])<<24, data: body})
		}
		p = p[15+size:]
	}
	return messages
}

func TestFFmpegCadenceCuts(t *testing.T) {
	if os.Getenv("THESEUS_FFMPEG_TEST") != "1" {
		t.Skip("set THESEUS_FFMPEG_TEST=1 for the FFmpeg interoperability test")
	}
	t.Run("IPBB", func(t *testing.T) { checkCadenceCuts(t, "2", "30", 28, 16) })
	t.Run("IP", func(t *testing.T) { checkCadenceCuts(t, "0", "30", 31, 0) })
	t.Run("intra", func(t *testing.T) { checkCadenceCuts(t, "0", "1", 11, 0) })
}

func checkCadenceCuts(t *testing.T, bf, gop string, wantFrames, wantB int) {
	ctx, stop := context.WithTimeout(context.Background(), 20*time.Second)
	defer stop()
	fixture, err := exec.CommandContext(ctx, "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x90:r=30",
		"-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-ac", "2", "-t", "0.7", "-c:v", "libx264",
		"-bf", bf, "-g", gop, "-x264-params", "b-adapt=0:scenecut=0", "-c:a", "aac", "-f", "flv", "pipe:1").Output()
	if err != nil {
		t.Fatal(err)
	}
	media := fixtureMedia(t, fixture)
	h := setup(true)
	h.preserveCadence = bf == "0"
	var prev *generation
	for i, limit := range []int{8, 9, 7, 7} {
		next := &generation{id: int64(i + 1)}
		frames := 0
		for _, m := range media {
			h.media(next, m, int64(m.ts))
			if m.kind == video && m.data[1] == 1 {
				frames++
				if frames == limit {
					break
				}
			}
		}
		if prev != nil {
			h.disconnect(prev, 300)
			if h.event["failover"]["cadence_splice"] != true || (bf != "0" && h.event["failover"]["discarded_video_tail"] != i%3) {
				t.Fatalf("unexpected cut %v", h.event["failover"])
			}
		}
		prev = next
	}
	var output bytes.Buffer
	output.Write(flvHeader)
	for _, m := range h.output {
		writeFLVPacket(&output, m)
	}
	decoder := exec.CommandContext(ctx, "ffmpeg", "-v", "error", "-xerror", "-i", "pipe:0", "-map", "0", "-f", "null", "-")
	decoder.Stdin = bytes.NewReader(output.Bytes())
	if log, err := decoder.CombinedOutput(); err != nil {
		t.Fatalf("decoder: %v %s", err, log)
	}
	probe := exec.CommandContext(ctx, "ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pts,pict_type", "-of", "json", "pipe:0")
	probe.Stdin = &output
	result, err := probe.Output()
	if err != nil {
		t.Fatal(err)
	}
	var decoded struct {
		Frames []struct {
			PTS  int64
			Type string `json:"pict_type"`
		}
	}
	if err := json.Unmarshal(result, &decoded); err != nil {
		t.Fatal(err)
	}
	bFrames := 0
	for i, f := range decoded.Frames {
		if f.Type == "B" {
			bFrames++
		}
		if i > 0 {
			if gap := f.PTS - decoded.Frames[i-1].PTS; gap < 32 || gap > 35 {
				t.Fatalf("decoded gap of %d ms at picture %d", gap, i)
			}
		}
	}
	if len(decoded.Frames) != wantFrames || bFrames != wantB {
		t.Fatalf("unexpected decoded sequence: %d pictures, %d B", len(decoded.Frames), bFrames)
	}
}

// Opt-in interoperability test with independent publishers, receiver,
// demuxer and decoders. No media or credentials leave the loopback interface.
func TestFFmpegHandoff(t *testing.T) {
	if os.Getenv("THESEUS_FFMPEG_TEST") != "1" {
		t.Skip("set THESEUS_FFMPEG_TEST=1 for the FFmpeg interoperability test")
	}
	ctx, stop := context.WithTimeout(context.Background(), 25*time.Second)
	defer stop()
	tmp := t.TempDir()
	capture := filepath.Join(tmp, "capture.flv")
	reserved, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	target := "rtmp://" + reserved.Addr().String() + "/live"
	reserved.Close()
	receiver := exec.CommandContext(ctx, "ffmpeg", "-v", "error", "-listen", "1", "-i", target+"/loopback-destination", "-map", "0", "-c", "copy", capture)
	var receiverLog bytes.Buffer
	receiver.Stderr = &receiverLog
	if err := receiver.Start(); err != nil {
		t.Fatal(err)
	}
	receiverDone := make(chan error, 1)
	go func() { receiverDone <- receiver.Wait() }()
	events := make(chan fields, 128)
	result := make(chan error, 1)
	runCtx, cancel := context.WithCancel(ctx)
	defer cancel()
	go func() {
		o := options{listen: "127.0.0.1:0", stdin: true, strict: true, watchdog: 600, freeze: 100, target: target}
		for range 40 {
			err := run(runCtx, o, strings.NewReader(`{"stream_key":"loopback-destination","ingest_token":"test-producer"}`), func(name string, v fields) {
				v["event"] = name
				events <- v
			})
			if _, ok := err.(*net.OpError); ok && err.(*net.OpError).Op == "dial" {
				time.Sleep(50 * time.Millisecond)
				continue
			}
			result <- err
			return
		}
		result <- fmt.Errorf("receiver did not listen")
	}()
	wait := func(event string) fields {
		t.Helper()
		for {
			select {
			case v := <-events:
				t.Log(v)
				if v["event"] == event {
					return v
				}
			case e := <-result:
				t.Fatalf("relay ended: %v", e)
			case <-ctx.Done():
				t.Fatalf("timeout waiting for %s", event)
			}
		}
	}
	source := "rtmp://" + wait("ingest_listening")["address"].(string) + "/ingest/test-producer"
	producer := func(color string, frequency string) *exec.Cmd {
		c := exec.CommandContext(ctx, "ffmpeg", "-v", "error", "-re", "-f", "lavfi", "-i", "color="+color+":s=320x180:r=30", "-f", "lavfi", "-i", "sine=frequency="+frequency+":sample_rate=48000", "-ac", "2", "-c:a", "aac", "-c:v", "libx264", "-preset", "ultrafast", "-tune", "zerolatency", "-g", "30", "-bf", "0", "-f", "flv", source)
		c.Stderr = os.Stderr
		if err := c.Start(); err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() {
			if c.ProcessState == nil {
				c.Process.Kill()
				c.Wait()
			}
		})
		return c
	}
	first := producer("red", "440")
	wait("generation_committed")
	second := producer("blue", "880")
	wait("standby_ready")
	time.Sleep(650 * time.Millisecond)
	first.Process.Kill()
	first.Wait()
	wait("failover")
	time.Sleep(1400 * time.Millisecond)
	second.Process.Kill()
	second.Wait()
	wait("filler_started")
	time.Sleep(450 * time.Millisecond)
	cancel()
	if err := <-result; err != nil {
		t.Fatal(err)
	}
	if err := <-receiverDone; err != nil {
		t.Fatalf("capture: %v %s", err, receiverLog.String())
	}
	probe, err := exec.CommandContext(ctx, "ffprobe", "-v", "error", "-show_entries", "packet=codec_type,dts", "-of", "json", capture).Output()
	if err != nil {
		t.Fatal(err)
	}
	var media struct {
		Packets []struct {
			Track string `json:"codec_type"`
			DTS   int64  `json:"dts"`
		}
	}
	if err := json.Unmarshal(probe, &media); err != nil {
		t.Fatal(err)
	}
	count := map[string]int{}
	last := map[string]int64{}
	gaps := map[string]int64{}
	for _, p := range media.Packets {
		if count[p.Track] > 0 {
			gap := p.DTS - last[p.Track]
			if gap <= 0 {
				t.Fatalf("non-monotonic %s at %d", p.Track, p.DTS)
			}
			gaps[p.Track] = max(gaps[p.Track], gap)
		}
		count[p.Track]++
		last[p.Track] = p.DTS
	}
	t.Logf("packets %v, max DTS gaps in ms %v", count, gaps)
	if count["video"] < 50 || count["audio"] < 85 || gaps["video"] > 150 || gaps["audio"] > 66 {
		t.Fatal("missing or discontinuous media")
	}
	decoded, err := exec.CommandContext(ctx, "ffmpeg", "-v", "error", "-xerror", "-i", capture, "-map", "0:v", "-vf", "scale=1:1,format=rgb24", "-fps_mode", "passthrough", "-f", "rawvideo", "pipe:1", "-map", "0:a", "-f", "null", "-").Output()
	if err != nil {
		t.Fatal(err)
	}
	if len(decoded) < 150 || decoded[0] < 180 || decoded[len(decoded)-1] < 180 {
		t.Fatal("decoded output did not switch from red to blue")
	}
}
