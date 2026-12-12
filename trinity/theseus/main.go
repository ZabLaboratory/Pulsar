// Command pulsar-theseus keeps one RTMP(S) publication across producer handoffs.
package main

import (
	"bufio"
	"bytes"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net"
	"net/url"
	"os"
	"os/exec"
	"os/signal"
	"strings"
	"sync"
	"syscall"
	"time"
)

type options struct {
	listen, target, provider, ca, serverName string
	stdin, strict                            bool
	watchdog, freeze                         int64
}
type credentials struct {
	Key   string `json:"stream_key"`
	Token string `json:"ingest_token"`
}

var errConfig = errors.New("invalid Theseus configuration")

func parseOptions(args []string) (options, error) {
	var o options
	f := flag.NewFlagSet("pulsar-theseus", flag.ContinueOnError)
	f.SetOutput(io.Discard) // never repeat unknown arguments or invalid values
	f.StringVar(&o.listen, "listen", "127.0.0.1:1935", "Local loopback ingest address")
	f.StringVar(&o.target, "target", "", "Destination rtmp[s]://host[:port]/app without key")
	f.BoolVar(&o.stdin, "config-stdin", false, "Read one line of JSON credentials from stdin")
	f.StringVar(&o.provider, "credential-command", "", "Credential executable (no arguments or shell)")
	f.BoolVar(&o.strict, "strict-contract", false, "Reject changes to AVC/AAC sequence headers")
	f.Int64Var(&o.watchdog, "watchdog-ms", 400, "Maximum time without video progress")
	f.Int64Var(&o.freeze, "filler-video-ms", 200, "Interval between frozen video pictures")
	f.StringVar(&o.ca, "platform-ca", "", "RTMPS destination CA certificate file")
	f.StringVar(&o.serverName, "platform-server-name", "", "RTMPS verified server name override")
	if err := f.Parse(args); err != nil {
		if errors.Is(err, flag.ErrHelp) {
			f.SetOutput(os.Stdout)
			f.PrintDefaults()
		}
		return o, err
	}
	host, _, err := net.SplitHostPort(o.listen)
	if err != nil || !net.ParseIP(host).IsLoopback() || f.NArg() != 0 || o.stdin == (o.provider != "") || o.watchdog < 1 || o.watchdog > 60000 || o.freeze < 1 || o.freeze > 60000 {
		return o, errConfig
	}
	return o, nil
}

const maxConfig = 65536

func decodeCredentials(r io.Reader) (credentials, error) {
	line, err := bufio.NewReaderSize(r, maxConfig+1).ReadSlice('\n')
	if (err != nil && !errors.Is(err, io.EOF)) || len(line) > maxConfig {
		return credentials{}, errConfig
	}
	var c credentials
	d := json.NewDecoder(bytes.NewReader(line))
	d.DisallowUnknownFields()
	if d.Decode(&c) != nil || d.Decode(new(any)) != io.EOF || strings.TrimSpace(c.Key) == "" || strings.TrimSpace(c.Token) == "" || c.Key == c.Token || strings.ContainsAny(c.Key+c.Token, "\x00\r\n") {
		return credentials{}, errConfig
	}
	return c, nil
}

type limitedBuffer struct{ data bytes.Buffer }

func (b *limitedBuffer) Write(p []byte) (int, error) {
	if b.data.Len()+len(p) > maxConfig {
		return 0, errConfig
	}
	return b.data.Write(p)
}

func (o options) credentials(ctx context.Context, in io.Reader) (credentials, error) {
	if o.stdin {
		return decodeCredentials(in)
	}
	ctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, o.provider)
	cmd.WaitDelay = time.Second
	var b limitedBuffer
	cmd.Stdout = &b
	// Do not copy stderr to diagnostics, even if the helper exits unsuccessfully.
	if cmd.Run() != nil || bytes.Contains(bytes.TrimSpace(b.data.Bytes()), []byte{'\n'}) {
		return credentials{}, errConfig
	}
	return decodeCredentials(&b.data)
}

func (o options) destination() (*url.URL, string, *tls.Config, error) {
	u, err := url.Parse(o.target)
	if err != nil || u.Hostname() == "" || u.User != nil || u.RawQuery != "" || u.ForceQuery || u.Fragment != "" || strings.Trim(u.Path, "/") == "" || len(o.target) > 4096 {
		return nil, "", nil, errConfig
	}
	port := u.Port()
	if u.Scheme == "rtmp" {
		if !net.ParseIP(u.Hostname()).IsLoopback() || o.ca != "" || o.serverName != "" {
			return nil, "", nil, errConfig
		}
		if port == "" {
			port = "1935"
		}
		return u, net.JoinHostPort(u.Hostname(), port), nil, nil
	}
	if u.Scheme != "rtmps" {
		return nil, "", nil, errConfig
	}
	if port == "" {
		port = "443"
	}
	cfg := &tls.Config{MinVersion: tls.VersionTLS12, ServerName: u.Hostname()}
	if o.serverName != "" {
		cfg.ServerName = o.serverName
	}
	if o.ca != "" {
		pem, err := os.ReadFile(o.ca)
		cfg.RootCAs = x509.NewCertPool()
		if err != nil || !cfg.RootCAs.AppendCertsFromPEM(pem) {
			return nil, "", nil, errConfig
		}
	}
	return u, net.JoinHostPort(u.Hostname(), port), cfg, nil
}

type input struct {
	g *generation
	m message
}

func servePublisher(ctx context.Context, conn net.Conn, token string, inputs chan<- input) {
	defer conn.Close()
	stop := context.AfterFunc(ctx, func() { conn.Close() })
	defer stop()
	c := newWire(conn)
	if err := c.acceptPublisher(token); err != nil {
		return
	}
	g := &generation{close: func() { conn.Close() }}
	deliver := func(m message) bool {
		select {
		case inputs <- input{g, m}:
			return true
		case <-ctx.Done():
			return false
		}
	}
	defer deliver(message{})
	if !deliver(message{kind: 1}) {
		return
	}
	for {
		m, err := c.next()
		if err != nil {
			return
		}
		switch m.kind {
		case audio, video, metadata:
			if m.stream != 1 || !deliver(m) {
				return
			}
		case 17, 20:
			vals, err := commandValues(m)
			if err != nil {
				return
			}
			switch vals[0] {
			case "deleteStream", "closeStream", "FCUnpublish", "publish":
				return
			}
		}
	}
}

func serve(ctx context.Context, listener net.Listener, down *wire, stream uint32, token string, o options, events func(string, fields)) error {
	ctx, cancel := context.WithCancel(ctx)
	var group sync.WaitGroup
	defer func() { cancel(); listener.Close(); down.Close(); group.Wait() }()
	r := newRelay(o, func(m message) error { m.stream = stream; return down.send(m) }, events)
	defer func() {
		events("theseus_stats", fields{"egress_connections": 1, "handoffs": r.counts.handoffs, "failovers": r.counts.failovers,
			"filler_video_frames": r.counts.freeze, "filler_audio_frames": r.counts.silent, "audio_hole_filler_frames": r.counts.holeFrames,
			"audio_hole_events": r.counts.holes, "last_egress_ts": r.latest()})
	}()
	failures := make(chan error, 2)
	inputs := make(chan input)
	group.Add(2)
	go func() { defer group.Done(); failures <- down.monitor() }()
	go func() {
		defer group.Done()
		slots := make(chan struct{}, 8)
		for {
			conn, err := listener.Accept()
			if err != nil {
				failures <- err
				return
			}
			select {
			case slots <- struct{}{}:
				group.Add(1)
				go func() {
					defer group.Done()
					defer func() { <-slots }()
					servePublisher(ctx, conn, token, inputs)
				}()
			default:
				conn.Close()
			}
		}
	}()
	events("egress_published", fields{"egress_connections": 1, "tls": strings.HasPrefix(o.target, "rtmps://")})
	events("ingest_listening", fields{"address": listener.Addr().String()})
	start := time.Now()
	ticker := time.NewTicker(5 * time.Millisecond)
	defer ticker.Stop()
	var epoch int64
	for r.err == nil {
		select {
		case <-ctx.Done():
			return nil
		case err := <-failures:
			return err
		case <-ticker.C:
			r.tick(time.Since(start).Milliseconds())
		case i := <-inputs:
			now := time.Since(start).Milliseconds()
			switch i.m.kind {
			case 0:
				r.disconnect(i.g, now)
			case 1:
				epoch++
				i.g.id = epoch
				i.g.lastAudio = now
				events("engine_publish", fields{"epoch": epoch})
			default:
				r.media(i.g, i.m, now)
			}
		}
	}
	return r.err
}

func run(ctx context.Context, o options, in io.Reader, events func(string, fields)) error {
	u, address, cfg, err := o.destination()
	if err != nil {
		return err
	}
	creds, err := o.credentials(ctx, in)
	if err != nil {
		return err
	}
	listener, err := net.Listen("tcp", o.listen)
	if err != nil {
		return err
	}
	defer listener.Close()
	d := &net.Dialer{Timeout: 10 * time.Second}
	var conn net.Conn
	if cfg == nil {
		conn, err = d.DialContext(ctx, "tcp", address)
	} else {
		dialer := tls.Dialer{NetDialer: d, Config: cfg}
		conn, err = dialer.DialContext(ctx, "tcp", address)
	}
	if err != nil {
		return err
	}
	defer conn.Close()
	stop := context.AfterFunc(ctx, func() { conn.Close() })
	defer stop()
	down := newWire(conn)
	stream, err := down.publish(strings.Trim(u.Path, "/"), o.target, creds.Key)
	creds.Key = ""
	if err != nil {
		return err
	}
	return serve(ctx, listener, down, stream, creds.Token, o, events)
}

func main() {
	o, err := parseOptions(os.Args[1:])
	if errors.Is(err, flag.ErrHelp) {
		return
	}
	if err != nil || disableCoreDumps() != nil {
		fmt.Fprintln(os.Stderr, "Invalid startup configuration. See --help.")
		os.Exit(2)
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	out := json.NewEncoder(os.Stdout)
	err = run(ctx, o, os.Stdin, func(name string, v fields) { v["event"] = name; _ = out.Encode(v) })
	cancel()
	if err != nil {
		if errors.Is(err, errConfig) {
			fmt.Fprintln(os.Stderr, "Invalid destination or credentials.")
			os.Exit(2)
		}
		fmt.Fprintln(os.Stderr, "Theseus publication unavailable or lost.")
		os.Exit(1)
	}
}
