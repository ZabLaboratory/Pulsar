package main

import (
	"errors"
	"fmt"
	"io"
	"os"
	"sync"
	"time"

	"pulsar.local/trinity/internal/playback"
)

// One sequential writer per renderer. The healthy renderer can complete
// tick N+1 while its peer is still timing out on N. The controller waits
// for at least one successful write per tick. Eight immutable snapshots
// cover a 100 ms timeout at 60 Hz. A slot is never reused until both
// writers have released it, even on shutdown or failure.
type transmission struct {
	frame     int
	deadline  time.Time
	data      []byte
	header    [24]byte
	completed chan bool
	readers   sync.WaitGroup
}

type lanes struct {
	immutable bool
	pending   [8]transmission
	workers   []chan *transmission
	closed    sync.WaitGroup
	finish    sync.Once
}

func newLanes(pipes []io.WriteCloser) *lanes {
	l := new(lanes)
	for i, pipe := range pipes {
		queue := make(chan *transmission, len(l.pending))
		l.workers = append(l.workers, queue)
		l.closed.Add(1)
		go func() {
			defer l.closed.Done()
			defer playback.Lock()()
			alive := true
			for t := range queue {
				if alive {
					// The header and body share one deadline, including queue time.
					if timed, ok := pipe.(interface{ setFrameDeadline(time.Time) }); ok {
						timed.setFrameDeadline(t.deadline)
					}
					for _, buf := range [][]byte{t.header[:], t.data} {
						n, err := pipe.Write(buf)
						if err != nil || n != len(buf) {
							alive = false
							pipe.Close()
							fmt.Fprintf(os.Stderr, "{\"event\":\"engine_lost\",\"slot\":%d,\"frame\":%d}\n", i, t.frame)
							break
						}
					}
				}
				t.completed <- alive
				t.readers.Done()
			}
			if alive {
				pipe.Close()
			}
		}()
	}
	return l
}

func (l *lanes) close() {
	l.finish.Do(func() {
		for _, q := range l.workers {
			close(q)
		}
		l.closed.Wait()
	})
}

func (l *lanes) send(frame int, prefix [24]byte, payload []byte) error {
	t := &l.pending[frame%len(l.pending)]
	t.readers.Wait()
	t.frame = frame
	t.deadline = time.Now().Add(100 * time.Millisecond)
	t.header = prefix
	if l.immutable {
		// The cache never edits a snapshot, even after eviction. This
		// reference keeps it alive until both sequential writers finish.
		t.data = payload
	} else {
		t.data = append(t.data[:0], payload...)
	}
	t.completed = make(chan bool, len(l.workers))
	t.readers.Add(len(l.workers))
	for _, q := range l.workers {
		q <- t
	}
	for range l.workers {
		if <-t.completed {
			return nil
		}
	}
	return errors.New("all engines disconnected")
}
