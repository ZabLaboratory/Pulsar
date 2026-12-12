package main

import (
	"context"
	"crypto/tls"
	"errors"
	"net"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

// Validate both endpoints before contacting either one. Compare the configured
// authorities, including default ports, independently of application paths.
type destination struct {
	name, target, app, address string
	config                     *tls.Config
}

func (o options) destinations() ([]destination, error) {
	if o.secondaryTarget == "" && (o.secondaryCA != "" || o.secondaryServerName != "") {
		return nil, errConfig
	}
	var result []destination
	var previous string
	for i, endpoint := range []options{o, {target: o.secondaryTarget, ca: o.secondaryCA, serverName: o.secondaryServerName}} {
		if i == 1 && endpoint.target == "" {
			break
		}
		u, addr, cfg, err := endpoint.destination()
		if err != nil {
			return nil, err
		}
		host, port, _ := net.SplitHostPort(addr)
		n, err := strconv.ParseUint(port, 10, 16)
		if err != nil || n == 0 {
			return nil, errConfig
		}
		host = strings.TrimSuffix(strings.ToLower(host), ".")
		if ip := net.ParseIP(host); ip != nil {
			host = ip.String()
		}
		authority := net.JoinHostPort(host, strconv.Itoa(int(n)))
		if authority == previous {
			return nil, errConfig
		}
		previous = authority
		result = append(result, destination{[]string{"primary", "secondary"}[i], endpoint.target, strings.Trim(u.Path, "/"), addr, cfg})
	}
	return result, nil
}

type publication struct {
	*wire
	stream uint32
}

func (p publication) sendMedia(m message) error {
	m.stream = p.stream
	return p.send(m)
}

// Only the relay loop changes availability or emits events. A worker owns
// each handshake, monitor and (in dual mode) media writer. The payloads
// emitted by the relay are immutable, so the two queues share their bytes.
type outlet struct {
	name   string
	cancel context.CancelFunc
	queue  chan message
	bytes  atomic.Int64
	active bool
	failed bool
}

type change struct {
	outlet *outlet
	pub    publication
	reason string
	cause  error
}

type egress struct {
	outlets              []*outlet
	changes              chan change
	events               func(string, fields)
	workers              sync.WaitGroup
	single               publication
	published, remaining int
}

var errNoEgress = errors.New("no remaining publication")

func startEgress(ctx context.Context, destinations []destination, creds credentials, events func(string, fields)) *egress {
	// At most one successful start and one terminal event per worker.
	e := &egress{events: events, remaining: len(destinations), changes: make(chan change, 2*len(destinations))}
	for i, d := range destinations {
		worker, cancel := context.WithCancel(ctx)
		out := &outlet{name: d.name, cancel: cancel}
		key := creds.Key
		if i == 1 {
			key = creds.SecondaryKey
		}
		if len(destinations) == 2 {
			out.queue = make(chan message, maxGOPPackets+16)
		}
		e.outlets = append(e.outlets, out)
		e.workers.Add(1)
		go e.publish(worker, d, key, out, out.queue)
	}
	return e
}

func (e *egress) close() {
	for _, out := range e.outlets {
		out.cancel()
	}
	e.workers.Wait()
}

func (e *egress) publish(ctx context.Context, d destination, key string, out *outlet, queue <-chan message) {
	defer e.workers.Done()
	reason := "connect"
	var err error
	defer func() { e.changes <- change{outlet: out, reason: reason, cause: err} }()
	dialer := &net.Dialer{Timeout: 10 * time.Second}
	var conn net.Conn
	if d.config == nil {
		conn, err = dialer.DialContext(ctx, "tcp", d.address)
	} else {
		td := tls.Dialer{NetDialer: dialer, Config: d.config}
		conn, err = td.DialContext(ctx, "tcp", d.address)
	}
	if err != nil {
		return
	}
	stop := context.AfterFunc(ctx, func() { conn.Close() })
	defer stop()
	var done chan struct{}
	defer func() {
		conn.Close()
		if done != nil {
			<-done
		}
	}()
	reason = "publish"
	down := newWire(conn)
	stream, err := down.publish(d.app, d.target, key)
	key = ""
	if err != nil {
		return
	}
	pub := publication{down, stream}
	e.changes <- change{outlet: out, pub: pub}
	reason = "connection"
	if queue == nil {
		err = down.monitor()
		return
	}
	done = make(chan struct{})
	go func() { down.monitor(); close(done) }()

	for {
		select {
		case <-ctx.Done():
			return
		case <-done:
			return
		case m := <-queue:
			if ctx.Err() != nil {
				return
			}
			if pub.sendMedia(m) != nil {
				reason = "write"
				return
			}
			out.bytes.Add(-int64(len(m.data)))
		}
	}
}

func (e *egress) update(c change) error {
	out := c.outlet
	// A queue limit can retire a pending publication.
	if out.failed {
		return nil
	}
	if c.reason == "" {
		out.active = true
		e.published++
		_, encrypted := c.pub.Conn.(*tls.Conn)
		v := fields{"egress_connections": e.published, "tls": encrypted}
		if len(e.outlets) == 1 {
			e.single = c.pub
		} else {
			v["destination"] = out.name
		}
		e.events("egress_published", v)
		return nil
	}
	out.failed = true
	out.cancel()
	out.queue = nil
	e.remaining--
	if out.active {
		e.published--
	}
	if len(e.outlets) == 2 {
		e.events("egress_failed", fields{"destination": out.name, "reason": c.reason, "egress_connections": e.published})
	}
	if len(e.outlets) == 1 && c.cause != nil {
		return c.cause
	}
	if e.remaining == 0 {
		return errNoEgress
	}
	return nil
}

func (e *egress) send(m message) error {
	if len(e.outlets) == 1 {
		return e.single.sendMedia(m)
	}
	for _, out := range e.outlets {
		if out.failed {
			continue
		}
		// Allow a full standby GOP burst plus headers and in-flight media.
		if out.bytes.Add(int64(len(m.data))) <= 2*maxGOPBytes {
			select {
			case out.queue <- m:
				continue
			default:
			}
		}
		if err := e.update(change{outlet: out, reason: "backpressure"}); err != nil {
			return err
		}
	}
	return nil
}
