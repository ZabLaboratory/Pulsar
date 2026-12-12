package main

import (
	"bytes"
	"context"
	"crypto/tls"
	"encoding/json"
	"encoding/pem"
	"fmt"
	"io"
	"net"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const sampleCredentials = `{"stream_key":"fixture-upstream","ingest_token":"fixture-producer"}`

func TestMain(m *testing.M) {
	switch os.Getenv("THESEUS_TEST_HELPER") {
	case "ok":
		fmt.Println(sampleCredentials)
		return
	case "error":
		fmt.Fprintln(os.Stderr, sampleCredentials)
		os.Exit(1)
	case "long":
		fmt.Print(strings.Repeat("x", maxConfig+12))
		return
	default:
		os.Exit(m.Run())
	}
}

func TestCredentialSources(t *testing.T) {
	path, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	for _, mode := range []string{"ok", "long", "error"} {
		t.Setenv("THESEUS_TEST_HELPER", mode)
		c, err := (options{provider: path}).credentials(context.Background(), nil)
		if mode == "ok" {
			if err != nil || c.Token != "fixture-producer" {
				t.Fatal("helper rejected")
			}
		} else if err != errConfig {
			t.Fatal("helper output not rejected safely")
		}
	}
	for _, input := range []string{"{}", sampleCredentials + "{}", `{"stream_key":"abc","ingest_token":"abc"}`, strings.Repeat(" ", maxConfig) + sampleCredentials} {
		if _, err := decodeCredentials(strings.NewReader(input)); err == nil {
			t.Fatal("bad input admitted")
		}
	}
	for _, args := range [][]string{{}, {"--config-stdin", "--credential-command", "tool"}, {"--config-stdin", "--listen", "0.0.0.0:1234"}, {"--config-stdin", "--watchdog-ms", "0"}} {
		if _, err := parseOptions(args); err == nil {
			t.Fatal("bad flags admitted")
		}
	}
	for _, target := range []string{"http://127.0.0.1/app", "rtmp://example.test/a", "rtmps://u:p@example.test/app", "rtmps://example.test/a?token=test"} {
		if _, _, _, err := (options{target: target}).destination(); err == nil {
			t.Fatal("bad destination admitted")
		}
	}
}

func TestAMFBounds(t *testing.T) {
	p := appendAMF(appendAMF(nil, "connect"), 1.0)
	ecma := append([]byte{8, 0, 0, 0, 1}, appendAMF(nil, object{"app": "héllo"})[1:]...)
	data := append(bytes.Clone(p), ecma...)
	vals, err := commandValues(message{kind: 20, data: data})
	if err != nil || vals[2].(object)["app"] != "héllo" {
		t.Fatal("AMF round trip")
	}
	for _, suffix := range [][]byte{{2, 0, 20, 'x'}, {10, 255, 255, 255, 255}, bytes.Repeat([]byte{3, 0, 1, 'x'}, 34)} {
		if _, err := commandValues(message{kind: 20, data: append(bytes.Clone(p), suffix...)}); err == nil {
			t.Fatal("malformed AMF accepted")
		}
	}
}

func TestRTMPWire(t *testing.T) {
	a, b := net.Pipe()
	defer a.Close()
	defer b.Close()
	sender, reader := newWire(a), newWire(b)
	data := bytes.Repeat([]byte{0xab}, 8201)
	go func() {
		sender.control(1, chunkOut)
		sender.send(message{kind: audio, ts: 0xffffff23, stream: 7, data: data})
		// One-byte payloads, then same length/delta with fmt 2 and fmt 3.
		a.Write([]byte{0x44, 0, 0, 2, 0, 0, 1, 8, 1, 0x84, 0, 0, 3, 2, 0xc4, 3})
		sender.control(1, 0)
	}()
	m, err := reader.next()
	if err != nil || m.ts != 0xffffff23 || m.stream != 7 || !bytes.Equal(m.data, data) {
		t.Fatal("extended timestamp/continuation")
	}
	for i, offset := range []uint32{2, 5, 8} {
		m, err = reader.next()
		if err != nil || m.ts != 0xffffff23+offset || !bytes.Equal(m.data, []byte{byte(i + 1)}) {
			t.Fatal("chunk header compression")
		}
	}
	if _, err = reader.next(); err == nil {
		t.Fatal("zero chunk size accepted")
	}
}

func TestUnauthenticatedMedia(t *testing.T) {
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer l.Close()
	b, err := net.Dial("tcp", l.Addr().String())
	if err != nil {
		t.Fatal(err)
	}
	defer b.Close()
	a, err := l.Accept()
	if err != nil {
		t.Fatal(err)
	}
	result := make(chan error, 1)
	go func() { defer a.Close(); result <- newWire(a).acceptPublisher("local") }()
	c := newWire(b)
	if err := c.handshake(false); err != nil {
		t.Fatal(err)
	}
	go io.Copy(io.Discard, c.r)
	if err := c.send(message{kind: video, data: idr, stream: 1}); err != nil {
		t.Fatal(err)
	}
	if err := <-result; err == nil {
		t.Fatal("accepted media before publish")
	}
}

func testTLS(t *testing.T) (net.Listener, string) {
	t.Helper()
	server := httptest.NewTLSServer(nil)
	defer server.Close()
	ca := filepath.Join(t.TempDir(), "local.pem")
	if err := os.WriteFile(ca, pem.EncodeToMemory(&pem.Block{Type: "CERTIFICATE", Bytes: server.Certificate().Raw}), 0600); err != nil {
		t.Fatal(err)
	}
	l, err := tls.Listen("tcp", "127.0.0.1:0", &tls.Config{Certificates: server.TLS.Certificates, MinVersion: tls.VersionTLS12})
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { l.Close() })
	return l, ca
}

func TestRTMPSRejectsWrongIdentity(t *testing.T) {
	l, ca := testTLS(t)
	for _, o := range []options{{ca: ca, serverName: "mismatch.test"}, {}} {
		o.target = "rtmps://" + l.Addr().String() + "/live"
		_, addr, cfg, err := o.destination()
		if err != nil {
			t.Fatal(err)
		}
		go func() {
			if conn, e := l.Accept(); e == nil {
				defer conn.Close()
				conn.(*tls.Conn).Handshake()
			}
		}()
		if c, err := tls.Dial("tcp", addr, cfg); err == nil {
			c.Close()
			t.Fatal("trusted invalid TLS peer")
		}
	}
}

// Use a generated miniature bitstream when the FFmpeg suite is enabled.
// The default suite uses structural packets and does not claim decodability.
func handoffPackets(t *testing.T) [][]byte {
	t.Helper()
	if os.Getenv("THESEUS_FFMPEG_TEST") != "1" {
		return [][]byte{avc, aac, idr, sound}
	}
	p, err := exec.Command("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=red:s=160x90:r=30", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "0.2", "-c:v", "libx264", "-tune", "zerolatency", "-c:a", "aac", "-f", "flv", "pipe:1").Output()
	if err != nil {
		t.Fatal(err)
	}
	out := make([][]byte, 4)
	for p = p[13:]; len(p) > 11; {
		size := int(read24(p[1:]))
		body := p[11 : 11+size]
		if (p[0] == audio || p[0] == video) && body[1] < 2 {
			idx := int(video - p[0] + body[1]*2)
			if out[idx] == nil {
				out[idx] = body
			}
		}
		p = p[15+size:]
	}
	for _, v := range out {
		if len(v) < 3 {
			t.Fatal("incomplete media fixture")
		}
	}
	return out
}

func TestOneRTMPSPublicationAcross100Handoffs(t *testing.T) {
	runHandoffs(t, 100)
}

func TestExtendedRTMPSHandoffs(t *testing.T) {
	if os.Getenv("THESEUS_ENDURANCE_TEST") != "1" {
		t.Skip("set THESEUS_ENDURANCE_TEST=1 for 500 real reconnects")
	}
	t.Setenv("THESEUS_FFMPEG_TEST", "1")
	runHandoffs(t, 500)
}

func runHandoffs(t *testing.T, handoffs int) {
	fixture := handoffPackets(t)
	l, ca := testTLS(t)
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	events := make(chan fields, 512)
	captured := make(chan message, 512)
	fail := make(chan error, 2)
	go func() {
		conn, err := l.Accept()
		if err != nil {
			fail <- err
			return
		}
		defer conn.Close()
		server := newWire(conn)
		if err = server.acceptPublisher("fixture-upstream"); err != nil {
			fail <- err
			return
		}
		for {
			m, err := server.next()
			if err != nil {
				return
			}
			captured <- m
		}
	}()
	o := options{listen: "127.0.0.1:0", target: "rtmps://" + l.Addr().String() + "/live", ca: ca, strict: true, watchdog: 5000, freeze: 100, stdin: true}
	go func() {
		fail <- run(ctx, o, strings.NewReader(sampleCredentials), func(name string, v fields) { v["event"] = name; events <- v })
	}()
	publishes := 0
	wait := func(name string) fields {
		t.Helper()
		for {
			select {
			case v := <-events:
				text, _ := json.Marshal(v)
				if bytes.Contains(text, []byte("fixture-")) {
					t.Fatal("credential in event")
				}
				if v["event"] == "egress_published" {
					publishes++
				}
				if v["event"] == "filler_started" {
					t.Fatal("unexpected filler")
				}
				if v["event"] == name {
					return v
				}
			case err := <-fail:
				t.Fatalf("server ended: %v", err)
			case <-ctx.Done():
				t.Fatalf("timeout: %s", name)
			}
		}
	}
	addr := wait("ingest_listening")["address"].(string)
	producer := func(token string) *wire {
		t.Helper()
		c, err := net.Dial("tcp", addr)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { c.Close() })
		w := newWire(c)
		_, err = w.publish("ingest", "rtmp://"+addr+"/ingest", token)
		if token != "fixture-producer" {
			if err == nil {
				t.Fatal("accepted wrong token")
			}
			c.Close()
			return nil
		}
		if err != nil {
			t.Fatal(err)
		}
		return w
	}
	producer("invalid")
	var last [2]int64
	var buffer bytes.Buffer
	buffer.Write([]byte{'F', 'L', 'V', 1, 5, 0, 0, 0, 9, 0, 0, 0, 0})
	capture := func(kind byte, data []byte) {
		t.Helper()
		select {
		case m := <-captured:
			if m.kind != kind || !bytes.Equal(m.data, data) {
				t.Fatal("unexpected media")
			}
			i := kind - audio
			if data[1] == 1 && (int64(m.ts) <= last[i] || int64(m.ts)-last[i] > 66) {
				t.Fatalf("DTS discontinuity %d to %d", last[i], m.ts)
			}
			last[i] = int64(m.ts)
			buffer.Write(be.AppendUint32(nil, uint32(kind)<<24|uint32(len(data))))
			buffer.Write(be.AppendUint32(nil, m.ts<<8|m.ts>>24))
			buffer.Write([]byte{0, 0, 0})
			buffer.Write(data)
			buffer.Write(be.AppendUint32(nil, uint32(len(data)+11)))
		case <-ctx.Done():
			t.Fatal("timed out receiving media")
		}
	}
	var prev *wire
	for i := 0; i <= handoffs; i++ {
		next := producer("fixture-producer")
		for j, p := range fixture[:3] {
			if err := next.send(message{kind: video - byte(j%2), stream: 1, data: p}); err != nil {
				t.Fatal(err)
			}
		}
		if prev == nil {
			wait("generation_committed")
			capture(video, fixture[0])
			capture(audio, fixture[1])
		} else {
			wait("standby_ready")
			prev.Close()
			e := wait("failover")
			if e["epoch"] != int64(i+1) || e["previous_epoch"] != int64(i) {
				t.Fatal("wrong epoch")
			}
		}
		capture(video, fixture[2])
		if err := next.send(message{kind: audio, stream: 1, ts: 21, data: fixture[3]}); err != nil {
			t.Fatal(err)
		}
		capture(audio, fixture[3])
		prev = next
	}
	if last[1] != int64(handoffs)*33+1 {
		t.Fatalf("accumulated video drift after %d handoffs: %d", handoffs, last[1])
	}
	t.Logf("%d handoffs across %d publication(s)", handoffs, publishes)
	if publishes != 1 {
		t.Fatalf("%d publications", publishes)
	}
	cancel()
	if err := <-fail; err != nil {
		t.Fatal(err)
	}
	if os.Getenv("THESEUS_FFMPEG_TEST") == "1" {
		cmd := exec.Command("ffmpeg", "-v", "error", "-xerror", "-i", "pipe:0", "-map", "0", "-f", "null", "-")
		cmd.Stdin = &buffer
		if data, err := cmd.CombinedOutput(); err != nil {
			t.Fatalf("decode: %s %v", data, err)
		}
	}
}
