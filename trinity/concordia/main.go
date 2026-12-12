package main

import (
	"context"
	"database/sql"
	_ "embed"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"math"
	"net"
	"os"
	"os/signal"
	"strings"
	"time"
)

//go:embed interfaces.json
var interfaces json.RawMessage

type options struct {
	name, bind, codec, ffmpeg, input, start, transport, track                     string
	width, height, fps, port, egress, jitter, clients, wait, epoch, depth, domain int
	frames, bytes, media                                                          int64
	audio, remote, lowLatency, isRelay                                            bool
	seconds                                                                       float64
}

func (c options) timeout() time.Duration { return time.Duration(c.seconds * float64(time.Second)) }
func (c options) validate() error {
	if !nameRE.MatchString(c.name) {
		return errors.New("invalid or missing --name")
	}
	if c.frames < 0 || c.bytes < 0 || c.width < 16 || c.width > 7680 || c.height < 16 || c.height > 4320 || c.fps < 1 || c.fps > 240 {
		return errors.New("invalid quotas, dimensions or frame rate")
	}
	if c.seconds <= 0 || c.seconds > 604800 || math.IsNaN(c.seconds) {
		return errors.New("invalid --seconds")
	}
	if c.codec != "h264" && c.codec != "hevc" {
		return errors.New("unsupported codec")
	}
	if ip := net.ParseIP(c.bind); ip == nil || (!ip.IsLoopback() && !c.remote) {
		return errors.New("specify an IP literal, non-loopback requires --allow-remote")
	}
	if c.transport != "ts" && (c.port < 1 || c.port > 65535) {
		return errors.New("invalid --port")
	}
	if c.isRelay && (c.egress < 1 || c.egress > 65535 || c.clients < 1 || c.clients > 64 || c.wait < 0 || c.wait > c.clients || c.jitter < 0 || c.jitter > 60000) {
		return errors.New("invalid relay configuration")
	}
	if c.start != "live-keyframe" && c.start != "beginning" && c.start != "live" {
		return errors.New("invalid --start-at")
	}
	return nil
}
func runCLI(ctx context.Context, args []string) (any, error) {
	var c options
	general := flag.NewFlagSet("pulsar-concordia", flag.ContinueOnError)
	db := general.String("db", "", "local SQLite file")
	general.Usage = func() {
		fmt.Fprintln(os.Stderr, "pulsar-concordia [--db FILE] interfaces|sources|inspect|audit|frame|ingest-{ts,srt,rtmp}|relay-{ts,srt,rtmp}|ptp-{master,slave}|st2110-{send,receive,sdp}|ndi-{list,probe} [options]")
	}
	if e := general.Parse(args); e != nil {
		return nil, e
	}
	command := general.Arg(0)
	if command == "" {
		general.Usage()
		return nil, errors.New("missing command")
	}
	f := flag.NewFlagSet(command, flag.ContinueOnError)
	f.StringVar(db, "db", *db, "local SQLite file")
	f.StringVar(&c.name, "name", "", "logical source name")
	f.IntVar(&c.port, "port", 0, "ingest or RTP port")
	f.IntVar(&c.egress, "egress-port", 0, "loopback TCP TS port")
	f.IntVar(&c.clients, "max-clients", 8, "concurrent readers (1..64)")
	f.IntVar(&c.wait, "wait-clients", 0, "wait for this many readers before ingest")
	f.StringVar(&c.start, "start-at", "live-keyframe", "live-keyframe, live or beginning")
	f.StringVar(&c.bind, "bind", "127.0.0.1", "IP literal")
	f.StringVar(&c.input, "input", "-", "MPEG-TS or raw video path, - for stdin")
	f.StringVar(&c.codec, "codec", "h264", "h264 or hevc")
	ff := os.Getenv("CONCORDIA_FFMPEG")
	if ff == "" {
		ff = "ffmpeg"
	}
	f.StringVar(&c.ffmpeg, "ffmpeg", ff, "FFmpeg executable")
	f.BoolVar(&c.remote, "allow-remote", false, "allow non-loopback transport")
	f.BoolVar(&c.audio, "audio", false, "include AAC")
	f.BoolVar(&c.lowLatency, "low-latency", false, "FFmpeg nobuffer probing (may lose initial samples)")
	f.Float64Var(&c.seconds, "seconds", 30, "ingest time limit")
	f.IntVar(&c.width, "width", 640, "declared width")
	f.IntVar(&c.height, "height", 360, "declared height")
	f.IntVar(&c.fps, "fps", 30, "declared frames per second")
	f.IntVar(&c.jitter, "jitter-buffer-ms", 300, "shared playout delay")
	f.Int64Var(&c.frames, "max-frames", 0, "retained samples per source (0 unlimited)")
	f.Int64Var(&c.bytes, "max-bytes", 0, "retained payload bytes per source (0 unlimited)")
	f.IntVar(&c.epoch, "epoch", 0, "frame cursor epoch")
	f.Int64Var(&c.media, "media-time-us", 0, "frame cursor media time")
	f.StringVar(&c.track, "essence", "video", "video or audio")
	f.IntVar(&c.depth, "depth", 10, "ST 2110 bit depth")
	f.IntVar(&c.domain, "domain", 127, "PTP domain")
	if e := f.Parse(general.Args()[1:]); e != nil {
		return nil, e
	}
	if f.NArg() != 0 {
		return nil, errors.New("unexpected positional argument")
	}
	switch command {
	case "interfaces":
		return interfaces, nil
	case "sources", "inspect", "audit", "frame":
	case "ingest-ts", "ingest-rtmp", "ingest-srt", "relay-ts", "relay-rtmp", "relay-srt":
		c.isRelay = strings.HasPrefix(command, "relay-")
		_, c.transport, _ = strings.Cut(command, "-")
		if e := c.validate(); e != nil {
			return nil, e
		}
	case "ptp-master", "ptp-slave", "st2110-send", "st2110-receive", "st2110-sdp", "ndi-list", "ndi-probe":
		return hardwareCLI(ctx, command, c, *db)
	default:
		return nil, errors.New("unknown command")
	}
	s, e := openStore(*db, c.frames, c.bytes)
	if e != nil {
		return nil, e
	}
	defer s.Close()
	switch command {
	case "sources":
		return s.sources()
	case "inspect", "audit":
		return s.inspect(c.name, command == "inspect")
	case "frame":
		var id, hash string
		if e = s.QueryRow("SELECT source_id,format_hash FROM sources WHERE logical_name=?", c.name).Scan(&id, &hash); e != nil {
			return nil, e
		}
		a, e := readSample(s.QueryRow(selectFrame+"AND epoch=? AND essence=? AND media_time_us=?", id, c.epoch, c.track, c.media))
		if e != nil {
			return nil, e
		}
		if e = s.QueryRow("SELECT format_hash FROM epochs WHERE source_id=? AND epoch=?", id, c.epoch).Scan(&hash); e != nil {
			return nil, e
		}
		return object{"source_id": id, "epoch": a.Epoch, "essence": a.Track, "sequence": a.Seq, "media_time_us": a.PTS, "duration_us": a.Duration, "dts_us": a.DTS, "format_hash": hash, "discontinuity": a.Reason, "payload_locator": fmt.Sprintf("sqlite://samples/%s/%d/%s/%d", id, a.Epoch, a.Track, a.PTS), "payload": a.Payload, "payload_sha256": digest(a.Payload)}, nil
	}
	return s.run(ctx, c)
}
func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	result, e := runCLI(ctx, os.Args[1:])
	if errors.Is(e, flag.ErrHelp) {
		return
	}
	if errors.Is(e, sql.ErrNoRows) {
		e = errors.New("source or frame not found")
	}
	if result != nil {
		if err := json.NewEncoder(os.Stdout).Encode(result); err != nil {
			e = errors.Join(e, err)
		}
	}
	if e != nil {
		json.NewEncoder(os.Stderr).Encode(object{"error": e.Error()})
		os.Exit(1)
	}
}
