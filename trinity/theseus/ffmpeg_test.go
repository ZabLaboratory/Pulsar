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
