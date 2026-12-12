package main

import (
	"context"
	"database/sql"
	"errors"
	"net"
	"sort"
	"sync"
	"time"
)

type latencyWindow struct {
	values []int64
	next   int
}

func (w *latencyWindow) add(v int64) {
	if len(w.values) < 20000 {
		w.values = append(w.values, v)
	} else {
		w.values[w.next] = v
	}
	w.next = (w.next + 1) % 20000
}
func (w *latencyWindow) report(out object, prefix string) {
	if len(w.values) == 0 {
		return
	}
	sort.Slice(w.values, func(i, j int) bool { return w.values[i] < w.values[j] })
	n := len(w.values)
	out[prefix+"_p50_us"] = w.values[n/2]
	out[prefix+"_p95_us"] = w.values[n*95/100]
	out[prefix+"_max_us"] = w.values[n-1]
	var mean float64
	for _, v := range w.values {
		mean += float64(v) / float64(n)
	}
	out[prefix+"_mean_us"] = mean
}

type anchor struct {
	wall  time.Time
	media int64
}
type client struct {
	ID           int    `json:"client_id"`
	Forwarded    int    `json:"forwarded"`
	Video        int    `json:"forwarded_video"`
	Audio        int    `json:"forwarded_audio"`
	Dropped      int    `json:"join_dropped"`
	Join         *int64 `json:"join_media_time_us"`
	Connected    int64  `json:"connected_wall_us"`
	First        int64  `json:"first_forward_wall_us"`
	Last         int64  `json:"last_forward_wall_us"`
	Disconnected bool   `json:"disconnected"`
	Drained      bool   `json:"drained"`
	Error        string `json:"error,omitempty"`
}
type relay struct {
	db  *store
	ref source
	cfg options
	net.Listener
	ctx    context.Context
	cancel context.CancelFunc
	wg     sync.WaitGroup
	// Closing the listener freezes the client set. Each connection then
	// drains its own cursor; totals across clients cannot prove completion.
	done          chan struct{}
	mu            sync.Mutex
	anchors       map[int]anchor
	active, ready int
	counters      map[string]int
	clients       []*client
	latency       latencyWindow
	seen          []int
}

func startRelay(db *store, ref source, cfg options, address string) (*relay, error) {
	ln, e := net.Listen("tcp", address)
	if e != nil {
		return nil, e
	}
	ctx, cancel := context.WithCancel(context.Background())
	r := &relay{db: db, ref: ref, cfg: cfg, Listener: ln, ctx: ctx, cancel: cancel, done: make(chan struct{}), anchors: map[int]anchor{}, counters: map[string]int{}}
	r.wg.Add(1)
	go r.accept()
	return r, nil
}
func (r *relay) accept() {
	defer r.wg.Done()
	for {
		conn, e := r.Accept()
		if e != nil {
			return
		}
		r.mu.Lock()
		if r.active >= r.cfg.clients {
			r.counters["clients_refused"]++
			r.mu.Unlock()
			conn.Close()
			continue
		}
		r.active++
		r.counters["clients"]++
		r.counters["clients_peak"] = max(r.counters["clients_peak"], r.active)
		c := &client{ID: r.counters["clients"], Connected: nowUS()}
		if len(r.clients) >= 128 {
			r.clients = r.clients[1:]
		}
		r.clients = append(r.clients, c)
		r.mu.Unlock()
		var cursor int64
		if r.cfg.start != "beginning" {
			e = r.db.QueryRow("SELECT coalesce(max(rowid),0) FROM samples WHERE source_id=?", r.ref.ID).Scan(&cursor)
		}
		r.wg.Add(1)
		r.mu.Lock()
		r.ready++
		r.mu.Unlock()
		go r.serve(conn, c, cursor, e)
	}
}
func (r *relay) serve(conn net.Conn, c *client, cursor int64, e error) {
	defer r.wg.Done()
	defer conn.Close()
	// A TS reader sends no data. Detect EOF even while waiting for a keyframe.
	ctx, cancel := context.WithCancel(r.ctx)
	defer cancel()
	go func() { var b [1]byte; conn.Read(b[:]); cancel() }()
	if e == nil {
		e = r.stream(ctx, conn, c, cursor)
	}
	r.mu.Lock()
	defer r.mu.Unlock()
	r.active--
	r.ready--
	c.Disconnected = true
	c.Drained = e == nil
	if e != nil {
		c.Error = e.Error()
		if ne, ok := e.(net.Error); ok && ne.Timeout() {
			r.counters["clients_dropped_slow"]++
		}
	} else {
		r.counters["clients_drained"]++
	}
}

func (r *relay) target(a sample) time.Time {
	r.mu.Lock()
	defer r.mu.Unlock()
	t, ok := r.anchors[a.Epoch]
	if !ok {
		// Anchor once in the monotonic time domain even if host wall time steps.
		now := time.Now()
		age := now.UnixMicro() - a.Arrival
		if age < 0 || age > 5000000 {
			age = 0
		}
		t = anchor{now.Add(time.Duration(int64(r.cfg.jitter)*1000-age) * time.Microsecond), a.decodeTime()}
		r.anchors[a.Epoch] = t
		r.seen = append(r.seen, a.Epoch)
	}
	return t.wall.Add(time.Duration(a.decodeTime()-t.media) * time.Microsecond)
}
func writeTS(conn net.Conn, b []byte) error {
	if e := conn.SetWriteDeadline(time.Now().Add(2 * time.Second)); e != nil {
		return e
	}
	_, e := conn.Write(b)
	return e
}

type joinState struct {
	started   bool
	epoch     int
	threshold *int64
}

func (j *joinState) accept(a sample, mode, codec string) (transition, send bool) {
	transition = j.started && j.epoch != a.Epoch
	// A timestamp threshold belongs to exactly one epoch. Invalidate it
	// before any join filtering, including when audio arrives first.
	if !j.started || transition {
		j.started = true
		j.epoch = a.Epoch
		j.threshold = nil
	}
	if mode != "live-keyframe" {
		return transition, true
	}
	if j.threshold == nil {
		if a.Track != "video" || !randomAccess(codec, a.Payload) {
			return transition, false
		}
		p := a.PTS
		j.threshold = &p
	}
	return transition, a.PTS >= *j.threshold
}
func (r *relay) stream(ctx context.Context, conn net.Conn, c *client, cursor int64) error {
	m := mux{codec: r.cfg.codec, audio: r.cfg.audio}
	if e := writeTS(conn, m.tables()); e != nil {
		return e
	}
	var join joinState
	var since int
	for {
		if e := ctx.Err(); e != nil {
			return e
		}
		finished := false
		select {
		case <-r.done:
			finished = true
		default:
		}
		a, e := r.db.after(r.ref.ID, cursor)
		if errors.Is(e, sql.ErrNoRows) {
			if finished {
				return nil
			}
			select {
			case <-ctx.Done():
				return ctx.Err()
			case <-r.done:
			case <-time.After(4 * time.Millisecond):
			}
			continue
		}
		if e != nil {
			return e
		}
		cursor = a.Row
		transition, send := join.accept(a, r.cfg.start, m.codec)
		if transition {
			r.mu.Lock()
			r.counters["epoch_transitions"]++
			r.mu.Unlock()
			m.cc = nil
			m.reset = true
			since = 0
			if e = writeTS(conn, m.tables()); e != nil {
				return e
			}
		}
		if !send {
			c.Dropped++
			r.mu.Lock()
			r.counters["join_dropped"]++
			r.mu.Unlock()
			continue
		}
		c.Join = join.threshold
		delay := time.Until(r.target(a))
		if delay > 0 {
			select {
			case <-ctx.Done():
				return ctx.Err()
			case <-time.After(delay):
			}
		}
		if since >= 30 {
			if e = writeTS(conn, m.tables()); e != nil {
				return e
			}
			since = 0
		}
		data := m.encode(a)
		if e = writeTS(conn, data); e != nil {
			return e
		}
		since++
		sent := nowUS()
		c.Forwarded++
		if c.First == 0 {
			c.First = sent
		}
		c.Last = sent
		if a.Track == "video" {
			c.Video++
		} else {
			c.Audio++
		}
		r.mu.Lock()
		if delay < -time.Second {
			r.counters["late_samples"]++
		}
		r.counters["forwarded"]++
		r.counters["forwarded_"+a.Track]++
		r.counters["bytes_out"] += len(data)
		if a.Arrival > 0 && sent >= a.Arrival {
			r.latency.add(sent - a.Arrival)
		}
		r.mu.Unlock()
	}
}
func (r *relay) finish(timeout time.Duration) object {
	r.Close()
	close(r.done)
	timer := time.AfterFunc(timeout, r.cancel)
	defer timer.Stop()
	r.wg.Wait()
	r.cancel()
	out := object{"source_id": r.ref.ID, "clients_detail": r.clients, "epochs_seen": r.seen}
	for _, k := range []string{"clients", "clients_peak", "clients_refused", "clients_dropped_slow", "clients_drained", "forwarded", "forwarded_video", "forwarded_audio", "bytes_out", "epoch_transitions", "late_samples", "join_dropped"} {
		out[k] = r.counters[k]
	}
	r.latency.report(out, "added_latency")
	return out
}
