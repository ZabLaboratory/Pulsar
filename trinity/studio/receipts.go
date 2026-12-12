package main

import (
	"bytes"
	"io"
	"time"
)

// This secondary trace is not a commit record. A single producer enqueues
// immutable JSON lines. Continuum still gates every release independently.
// Bound the backlog to 32 lines plus the in-flight write, then backpressure.
// Only the producer calls finish, after the last emit (including playout).
type receiptWriter struct {
	lines   chan []byte
	done    chan struct{}
	err     error
	slowest time.Duration
}

func newReceiptWriter(dst io.Writer) *receiptWriter {
	w := &receiptWriter{lines: make(chan []byte, 32), done: make(chan struct{})}
	go func(lines <-chan []byte) {
		defer close(w.done)
		for p := range lines {
			start := time.Now()
			n, err := dst.Write(p)
			w.slowest = max(w.slowest, time.Since(start))
			if err == nil && n != len(p) {
				err = io.ErrShortWrite
			}
			if err != nil {
				w.err = err
				return
			}
		}
	}(w.lines)
	return w
}

func (w *receiptWriter) Write(p []byte) (int, error) {
	select {
	case <-w.done:
		return 0, w.err
	default:
	}
	select {
	case w.lines <- bytes.Clone(p):
		return len(p), nil
	case <-w.done:
		return 0, w.err
	}
}

func (w *receiptWriter) finish() error {
	if w.lines != nil {
		close(w.lines)
		<-w.done
		w.lines = nil
	}
	return w.err
}
