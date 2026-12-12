package main

import (
	"bytes"
	"context"
	"encoding/json"
	"net"
	"strings"
	"testing"
	"time"
)

const dualCredentials = `{"stream_key":"fixture-upstream","ingest_token":"fixture-producer","secondary_stream_key":"fixture-independent"}`

func TestDualConfiguration(t *testing.T) {
	for _, o := range []options{
		{target: "rtmp://127.0.0.1/live", secondaryTarget: "rtmp://[::ffff:127.0.0.1]:1935/other"},
		{target: "rtmps://host.test/live", secondaryTarget: "rtmps://HOST.TEST.:0443/other"},
		{target: "rtmp://127.0.0.1/live", secondaryTarget: "rtmp://example.test/live"},
		{target: "rtmp://127.0.0.1/live", secondaryCA: "unconfigured"},
	} {
		if _, err := o.destinations(); err != errConfig {
			t.Fatal("invalid destination pair accepted")
		}
	}
	o := options{target: "rtmp://127.0.0.1:1901/live", secondaryTarget: "rtmp://127.0.0.1:1902/live", stdin: true}
	for _, input := range []string{sampleCredentials, strings.Replace(dualCredentials, "fixture-independent", "fixture-upstream", 1), strings.Replace(dualCredentials, "fixture-independent", "fixture-producer", 1)} {
		if err := run(t.Context(), o, strings.NewReader(input), nil); err != errConfig {
			t.Fatal("invalid secondary key accepted")
		}
	}
	o.secondaryTarget = ""
	if err := run(t.Context(), o, strings.NewReader(dualCredentials), nil); err != errConfig {
		t.Fatal("unpaired key accepted")
	}
}

// Simulate a platform accepting publish but losing the response on the wire.
type lostPublishAck struct {
	net.Conn
	dropped bool
}

func (c *lostPublishAck) Write(p []byte) (int, error) {
	if bytes.Contains(p, []byte("NetStream.Publish.Start")) {
		c.dropped = true
		return len(p), nil
	}
	return c.Conn.Write(p)
}

func TestDualEgress(t *testing.T) {
	for _, mode := range []string{"cut-primary", "lost-ack", "stalled-reader"} {
		t.Run(mode, func(t *testing.T) {
			primary, ca := testTLS(t)
			secondary, err := net.ListenTCP("tcp4", &net.TCPAddr{IP: net.IPv4(127, 0, 0, 1)})
			if err != nil {
				t.Fatal(err)
			}
			defer secondary.Close()
			deadline := time.Now().Add(8 * time.Second)
			secondary.SetDeadline(deadline)
			ctx, cancel := context.WithDeadline(t.Context(), deadline)
			defer cancel()
			context.AfterFunc(ctx, func() { primary.Close() })
			o, err := parseOptions([]string{"--listen", "127.0.0.1:0", "--config-stdin", "--target", "rtmps://" + primary.Addr().String() + "/live", "--platform-ca", ca, "--secondary-target", "rtmp://" + secondary.Addr().String() + "/live", "--watchdog-ms", "60000"})
			if err != nil {
				t.Fatal(err)
			}
			events := make(chan fields, 64)
			result := make(chan error, 1)
			go func() {
				result <- run(ctx, o, strings.NewReader(dualCredentials), func(name string, v fields) { v["event"] = name; events <- v })
			}()
			wait := func(name string) fields {
				t.Helper()
				for {
					select {
					case v := <-events:
						if b, _ := json.Marshal(v); bytes.Contains(b, []byte("fixture-")) {
							t.Fatal("event disclosed credentials")
						}
						if v["event"] == name {
							return v
						}
					case <-ctx.Done():
						t.Fatalf("timeout waiting for %s", name)
					}
				}
			}
			// The secondary accepts TCP but stalls before completing the handshake.
			b, err := secondary.Accept()
			if err != nil {
				t.Fatal(err)
			}
			defer b.Close()
			if mode == "stalled-reader" {
				if err := b.(*net.TCPConn).SetReadBuffer(4096); err != nil {
					t.Fatal(err)
				}
			}
			a, err := primary.Accept()
			if err != nil {
				t.Fatal(err)
			}
			defer a.Close()
			first := newWire(a)
			if err := first.acceptPublisher("fixture-upstream"); err != nil {
				t.Fatal(err)
			}
			first.SetReadDeadline(deadline)
			if v := wait("egress_published"); v["destination"] != "primary" || v["tls"] != true || v["egress_connections"] != 1 {
				t.Fatal(v)
			}
			addr := wait("ingest_listening")["address"].(string)
			producer, err := net.DialTimeout("tcp", addr, time.Second)
			if err != nil {
				t.Fatal(err)
			}
			defer producer.Close()
			w := newWire(producer)
			stream, err := w.publish("ingest", "rtmp://"+addr+"/ingest", "fixture-producer")
			if err != nil {
				t.Fatal(err)
			}
			send := func(kind byte, ts uint32, data []byte) {
				t.Helper()
				if err := w.send(message{kind: kind, stream: stream, ts: ts, data: data}); err != nil {
					t.Fatal(err)
				}
			}
			read := func(peer *wire, data []byte) message {
				t.Helper()
				m, err := peer.next()
				if err != nil || !bytes.Equal(m.data, data) || m.stream != 1 {
					t.Fatalf("unexpected media or transport error: %v", err)
				}
				return m
			}
			send(video, 0, avc)
			send(audio, 0, aac)
			send(video, 0, idr)
			var before []message
			for _, payload := range [][]byte{avc, aac, idr} {
				before = append(before, read(first, payload))
			}
			survivor := first
			if mode == "lost-ack" {
				loss := &lostPublishAck{Conn: b}
				if err := newWire(loss).acceptPublisher("fixture-independent"); err != nil || !loss.dropped {
					t.Fatalf("lost ack simulation failed: %v", err)
				}
				b.Close()
				if v := wait("egress_failed"); v["destination"] != "secondary" || v["reason"] != "publish" || v["egress_connections"] != 1 {
					t.Fatal(v)
				}
			} else {
				second := newWire(b)
				if err := second.acceptPublisher("fixture-independent"); err != nil {
					t.Fatal(err)
				}
				second.SetReadDeadline(deadline)
				if v := wait("egress_published"); v["destination"] != "secondary" || v["tls"] != false || v["egress_connections"] != 2 {
					t.Fatal(v)
				}
				for _, m := range before {
					other := read(second, m.data)
					if m.ts != other.ts || m.kind != other.kind {
						t.Fatal("egresses diverged")
					}
				}
				if mode == "stalled-reader" {
					// Saturate the small secondary TCP receive window. The healthy
					// receiver must progress before the five-second write timeout.
					first.SetReadDeadline(time.Now().Add(4 * time.Second))
					big := make([]byte, 8<<20)
					copy(big, predicted)
					be.PutUint32(big[5:], uint32(len(big)-9))
					send(video, 16, big)
					read(first, big)
					b.Close()
					if v := wait("egress_failed"); v["destination"] != "secondary" || v["egress_connections"] != 1 {
						t.Fatal(v)
					}
				} else {
					a.Close()
					if v := wait("egress_failed"); v["destination"] != "primary" || v["egress_connections"] != 1 {
						t.Fatal(v)
					}
					survivor = second
				}
			}
			send(video, 33, predicted)
			if m := read(survivor, predicted); m.ts != 33 || m.ts <= before[2].ts {
				t.Fatalf("survivor lost cadence: %v", m.ts)
			}
			if mode == "lost-ack" {
				secondary.SetDeadline(time.Now().Add(150 * time.Millisecond))
				if dup, err := secondary.Accept(); err == nil {
					dup.Close()
					t.Fatal("ambiguous publication retried")
				} else if ne, ok := err.(net.Error); !ok || !ne.Timeout() {
					t.Fatal(err)
				}
			}
			survivor.Close()
			select {
			case err := <-result:
				if err != errNoEgress {
					t.Fatalf("unexpected terminal result: %v", err)
				}
			case <-ctx.Done():
				t.Fatal("failed to terminate after last loss")
			}
		})
	}
}

func TestDualQueueLimits(t *testing.T) {
	for _, limit := range []string{"bytes", "packets"} {
		slow := &outlet{active: true, name: "primary", queue: make(chan message, 1), cancel: func() {}}
		healthy := &outlet{active: true, name: "secondary", queue: make(chan message, 1), cancel: func() {}}
		if limit == "bytes" {
			slow.bytes.Store(2 * maxGOPBytes)
		} else {
			slow.queue <- message{}
		}
		failures := 0
		e := egress{published: 2, remaining: 2, outlets: []*outlet{slow, healthy}, events: func(name string, v fields) {
			if name != "egress_failed" || v["destination"] != "primary" || v["reason"] != "backpressure" || v["egress_connections"] != 1 {
				t.Fatal(v)
			}
			failures++
		}}
		for i := range 3 {
			if err := e.send(message{ts: uint32(i), data: idr}); err != nil {
				t.Fatal(err)
			}
			select {
			case m := <-healthy.queue:
				if m.ts != uint32(i) {
					t.Fatal("wrong ordering")
				}
			default:
				t.Fatal("healthy destination starved")
			}
		}
		if failures != 1 || slow.queue != nil {
			t.Fatal("congested destination not retired exactly once")
		}
	}
}
