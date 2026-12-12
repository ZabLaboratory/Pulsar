package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"math"
	"net"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"time"
)

type trackState struct {
	last, nominal, next int64
}
type counts struct {
	Stored int   `json:"stored"`
	Bytes  int64 `json:"bytes"`
}
type gateway struct {
	db          *store
	ref         source
	cfg         options
	stats       map[string]int
	per         map[string]*counts
	tracks      map[string]*trackState
	origin      int64
	rate        map[string][]time.Time
	put         latencyWindow
	first, last sample
	mean, m2    float64
	min, max, n int64
}

func (g *gateway) loss(track, reason string) error {
	g.stats["gaps_recorded"]++
	key := map[string]string{"no_pts_drop": "dropped_no_pts", "oversize_drop": "dropped_oversize", "rate_limit_drop": "dropped_rate_limit", "duplicate": "dropped_duplicate"}[reason]
	if key == "" {
		key = "dropped_invalid"
	}
	g.stats[key]++
	return addGap(g.db, gap{g.ref.Epoch, -1, 1, 0, reason, track, g.ref.ID})
}
func (g *gateway) accept(a sample) error {
	g.stats["received"]++
	if g.cfg.transport != "ts" {
		now := time.Now()
		times := g.rate[a.Track]
		for len(times) > 0 && now.Sub(times[0]) >= 5*time.Second {
			times = times[1:]
		}
		if len(times) >= 1200 {
			return g.loss(a.Track, "rate_limit_drop")
		}
		g.rate[a.Track] = append(times, now)
	}
	a.Epoch = g.ref.Epoch
	if a.Track == "video" {
		a.Duration = (1000000 + int64(g.cfg.fps)/2) / int64(g.cfg.fps)
	}
	absolute := a.decodeTime()
	t := g.tracks[a.Track]
	var discontinuity *gap
	if t != nil {
		delta := absolute - t.last
		reason := ""
		switch {
		case a.Reason == "resync":
			reason = "resync"
		case delta == 0:
			return g.loss(a.Track, "duplicate")
		case delta < 0:
			reason = "timestamp_regression"
		case delta > 30000000:
			reason = "timestamp_jump"
		}
		if reason != "" {
			discontinuity = &gap{g.ref.Epoch, t.next - 1, -1, t.last - g.origin, reason, a.Track, g.ref.ID}
			a.Epoch++
			a.Reason = reason
			clear(g.tracks)
			t = nil
			g.stats["epoch_bumps"]++
		} else {
			if a.Track == "video" {
				g.n++
				if g.n == 1 || delta < g.min {
					g.min = delta
				}
				g.max = max(g.max, delta)
				diff := float64(delta) - g.mean
				g.mean += diff / float64(g.n)
				g.m2 += diff * (float64(delta) - g.mean)
			}
			if delta*2 > 3*t.nominal {
				missing := (delta+t.nominal/2)/t.nominal - 1
				discontinuity = &gap{g.ref.Epoch, t.next - 1, missing, t.last - g.origin + t.nominal, "sequence_skip", a.Track, g.ref.ID}
				t.next += missing
			}
		}
	}
	if len(g.tracks) == 0 {
		g.origin = a.PTS
	}
	if t == nil {
		t = &trackState{}
		g.tracks[a.Track] = t
	}
	a.Seq = t.next
	a.PTS -= g.origin
	if a.DTS != nil {
		d := absolute - g.origin
		a.DTS = &d
	}
	start := time.Now()
	e := g.db.put(&g.ref, a, discontinuity)
	if errors.Is(e, duplicate) {
		return g.loss(a.Track, "duplicate")
	}
	if e != nil {
		return e
	}
	g.put.add(time.Since(start).Microseconds())
	if discontinuity != nil {
		g.stats["gaps_recorded"]++
	}
	t.last = absolute
	t.nominal = a.Duration
	t.next++
	g.stats["stored"]++
	g.per[a.Track].Stored++
	g.per[a.Track].Bytes += int64(len(a.Payload))
	if a.Track == "video" {
		if g.first.Arrival == 0 {
			g.first = a
		}
		g.last = a
	}
	return nil
}
func (g *gateway) summary() object {
	media := g.last.PTS - g.first.PTS
	wall := g.last.Arrival - g.first.Arrival
	out := object{"source_id": g.ref.ID, "epoch": g.ref.Epoch, "transport": g.ref.Transport, "per_essence": g.per, "media_span_us": media, "wall_span_us": wall, "drift_us": media - wall, "delta_min_us": g.min, "delta_max_us": g.max, "delta_mean_us": g.mean, "delta_std_us": math.Sqrt(g.m2 / float64(max(g.n, 1))), "monotonic": g.min > 0 || g.n == 0}
	for _, k := range []string{"received", "stored", "dropped_backpressure", "dropped_rate_limit", "dropped_oversize", "dropped_no_pts", "dropped_duplicate", "dropped_invalid", "gaps_recorded", "epoch_bumps"} {
		out[k] = g.stats[k]
	}
	g.put.report(out, "store_put")
	return out
}
func (c options) format() object {
	o := object{"video": object{"codec": c.codec, "width": c.width, "height": c.height, "fps": c.fps}}
	if c.audio {
		o["audio"] = object{"codec": "aac", "sample_rate": 48000, "channels": 2}
	}
	return o
}

func (c options) listener(ctx context.Context) (*exec.Cmd, string, error) {
	addr := net.JoinHostPort(c.bind, strconv.Itoa(c.port))
	args := []string{"-hide_banner", "-nostdin", "-loglevel", "error"}
	if c.lowLatency {
		args = append(args, "-fflags", "nobuffer", "-probesize", "65536", "-analyzeduration", "0")
	}
	var endpoint string
	if c.transport == "srt" {
		endpoint = "srt://" + addr + "?mode=listener"
		url := endpoint + "&latency=120000"
		pass := os.Getenv("CONCORDIA_SRT_PASSPHRASE")
		if (pass != "" || !net.ParseIP(c.bind).IsLoopback()) && (len(pass) < 10 || len(pass) > 79 || strings.ContainsAny(pass, "&#\r\n")) {
			return nil, "", errors.New("set CONCORDIA_SRT_PASSPHRASE (10–79 bytes, no URL separators)")
		}
		if pass != "" {
			url += "&passphrase=" + pass
		}
		args = append(args, "-i", url)
	} else {
		endpoint = "rtmp://" + addr + "/live/" + c.name
		args = append(args, "-listen", "1", "-i", endpoint)
	}
	args = append(args, "-map", "0:v:0")
	if c.audio {
		args = append(args, "-map", "0:a:0?")
	}
	args = append(args, "-c", "copy", "-flush_packets", "1", "-f", "mpegts", "pipe:1")
	cmd := exec.CommandContext(ctx, c.ffmpeg, args...)
	// Do not echo FFmpeg diagnostics containing SRT URL credentials.
	if cmd.Err != nil {
		return nil, "", cmd.Err
	}
	return cmd, endpoint, nil
}
func (s *store) run(parent context.Context, c options) (object, error) {
	ctx, cancel := context.WithTimeout(parent, c.timeout())
	defer cancel()
	var input io.ReadCloser
	var cmd *exec.Cmd
	var e error
	endpoint := "mpegts:local"
	if c.transport == "ts" {
		if c.input == "-" {
			input = os.Stdin
		} else {
			input, e = os.Open(c.input)
		}
	} else {
		cmd, endpoint, e = c.listener(ctx)
		if e == nil {
			input, e = cmd.StdoutPipe()
		}
	}
	if e != nil {
		return nil, e
	}
	defer input.Close()
	ref, e := s.register(c.name, c.transport+"-mpegts-pts-90k", endpoint, c.format())
	if e != nil {
		return nil, e
	}
	var r *relay
	if c.isRelay {
		r, e = startRelay(s, ref, c, net.JoinHostPort("127.0.0.1", strconv.Itoa(c.egress)))
		if e != nil {
			return nil, e
		}
	}
	if cmd != nil {
		if e = cmd.Start(); e != nil {
			if r != nil {
				r.finish(0)
			}
			return nil, e
		}
	}
	if r != nil && c.wait > 0 {
		for ctx.Err() == nil {
			r.mu.Lock()
			active := r.ready
			r.mu.Unlock()
			if active >= c.wait {
				break
			}
			time.Sleep(5 * time.Millisecond)
		}
	}
	g := gateway{db: s, ref: ref, cfg: c, per: map[string]*counts{"video": {}, "audio": {}}, tracks: map[string]*trackState{}, stats: map[string]int{}, rate: map[string][]time.Time{}}
	p := parser{codec: c.codec, audio: c.audio, emit: g.accept, lost: g.loss}
	// Synchronous parsing applies bounded backpressure at the pipe instead
	// of losing data between the reader and the transaction boundary.
	stop := context.AfterFunc(ctx, func() { input.Close() })
	e = p.read(input)
	stop()
	if e != nil && ctx.Err() == nil {
		cancel()
	}
	if cmd != nil {
		err := cmd.Wait()
		if err != nil && e == nil && ctx.Err() == nil {
			e = fmt.Errorf("FFmpeg listener: %w", err)
		}
	}
	if ctx.Err() != nil && e == nil {
		e = ctx.Err()
	}
	if e == nil && g.per["video"].Stored == 0 {
		e = errors.New("no video received")
	}
	if e == nil && c.audio && g.per["audio"].Stored == 0 {
		e = errors.New("declared audio was not received")
	}
	out := g.summary()
	health, admission := "ok", "admitted"
	if g.stats["stored"] == 0 {
		health, admission = "lost", "lost"
	} else if e != nil || g.stats["gaps_recorded"] > 0 {
		health = "degraded"
	}
	_, healthErr := s.Exec(`UPDATE sources SET health=?,admission_state=?,jitter_us=?,last_seen_wall_us=?,updated_wall_us=? WHERE source_id=? AND epoch=?`, health, admission, out["delta_std_us"], nowUS(), nowUS(), ref.ID, g.ref.Epoch)
	if r != nil {
		drain := c.timeout()
		if e != nil || parent.Err() != nil {
			drain = 0
		}
		eg := r.finish(drain)
		audit, auditErr := s.inspect(c.name, false)
		out = object{"ingest": out, "egress": eg, "audit": audit}
		if e == nil {
			e = auditErr
		}
	}
	return out, errors.Join(e, healthErr)
}
