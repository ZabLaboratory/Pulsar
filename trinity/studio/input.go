package main

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"io"
	"os"
	"sync"
)

// Reserve space before the samples so a live cut can still be decided at
// playout, even if the file reader has already supplied the next picture.
const prefixBytes = 512

type inputQueue struct {
	recording *os.File
	rows      rowMode
	show      *Show
	feeds     []feed
	arena     *arena
	scratch   []byte
	pending   sync.WaitGroup
	loaded    []byte
	err       error
}

func (q *inputQueue) storage(i int) []byte {
	buf := q.scratch
	if q.arena != nil {
		at := (i % q.arena.count) * q.arena.stride
		end := at + q.arena.stride
		buf = q.arena.input[at:end:end]
	}
	return buf
}

func (q *inputQueue) read(i int) {
	q.loaded, q.err = samples(q.show, q.feeds, i, q.storage(i)[:prefixBytes], q.rows)
}

// A retained PCF5R packet is already the native cell wire format. Bound
// every read by this ring slot, including the prefix. The cell ignores
// recorded commands and verifies media against the closed journal.
func recordedPacket(src io.Reader, dst []byte, i int, format string, last bool) ([]byte, error) {
	if len(dst) < 4 {
		return nil, fmt.Errorf("short input slot")
	}
	if _, err := io.ReadFull(src, dst[:4]); err != nil {
		return nil, fmt.Errorf("retained frame %d prefix: %w", i, err)
	}
	size := int(binary.LittleEndian.Uint32(dst))
	if size <= 0 || size > len(dst)-4 {
		return nil, fmt.Errorf("retained frame %d length out of range", i)
	}
	p := dst[:size+4]
	if _, err := io.ReadFull(src, p[4:]); err != nil {
		return nil, fmt.Errorf("retained frame %d body: %w", i, err)
	}
	var buf [prefixBytes]byte
	head := fmt.Appendf(buf[:0], "PCF5R %d %s\n", i, format)
	if !bytes.HasPrefix(p[4:], head) {
		return nil, fmt.Errorf("wrong retained frame or format at %d", i)
	}
	if last {
		if n, err := src.Read(buf[:1]); n != 0 || err != io.EOF {
			return nil, fmt.Errorf("unexpected data after last retained frame")
		}
	}
	return p, nil
}

// Never pipeline a live gateway. Its gap decision belongs to this tick.
// The extra slot is disjoint from Twin's last Ring+1 requests, even if the
// survivor has replied while the lost worker is still replaying them.
func (q *inputQueue) prefetch(i int) {
	if q.arena == nil || q.arena.lead != 0 || q.arena.count != q.show.Ring+3 || i >= q.show.Frames {
		return
	}
	q.pending.Add(1)
	go func() { defer q.pending.Done(); q.read(i) }()
}

func (q *inputQueue) frame(i int, format string, cmd []byte) ([]byte, int, error) {
	q.pending.Wait()
	if q.recording != nil {
		p, err := recordedPacket(q.recording, q.storage(i), i, format, i+1 == q.show.Frames)
		return p, 0, err
	}
	if q.loaded == nil && q.err == nil {
		q.read(i)
	}
	if q.err != nil {
		return nil, 0, q.err
	}
	buf := q.loaded
	q.loaded = nil
	var prefix [prefixBytes]byte
	tag := "PCF5"
	if q.rows.Overhead() != 0 {
		tag = "PCF5R"
	}
	header := fmt.Appendf(prefix[:4], "%s %d %s\n", tag, i, format)
	header = append(header, cmd...)
	offset := prefixBytes - len(header)
	if offset < 0 {
		return nil, 0, fmt.Errorf("show header too long")
	}
	p := buf[offset:]
	copy(p, header)
	binary.LittleEndian.PutUint32(p, uint32(len(p)-4))
	return p, offset, nil
}

func samples(s *Show, feeds []feed, i int, p []byte, rows rowMode) ([]byte, error) {
	pts := int64(i/s.FPS)*1e9 + int64(i%s.FPS)*1e9/int64(s.FPS)
	var loading sync.WaitGroup
	// Also join outstanding inlet copies if a later file source fails.
	defer loading.Wait()
	var failures [8]error
	for j, src := range s.Sources {
		start := len(p)
		clip := feeds[j].clip
		if clip != nil && rows.Overhead() == 0 {
			p = fmt.Appendf(p, "clip.%s ", clip[i%len(clip)])
		}
		p = fmt.Appendf(p, "%s %d %d %d 0 %d 1 1\n", src.Name, src.Epoch, i, pts, src.OffsetNS)
		at := len(p)
		if rows.Overhead() != 0 {
			size := rows.Capacity()
			sound := 48000 / s.FPS * 4
			dst := p[at : at+size+sound]
			if in := feeds[j].inlet; in != nil {
				if data := in.claim(uint64(i)); data != nil {
					// Only the copy runs in parallel. Each claim and each
					// descriptor remains ordered on the show clock.
					n := len(data)
					target := dst[:n:n]
					p = p[:at+n]
					if n >= 1<<20 && len(feeds) > 1 {
						loading.Add(1)
						go func() {
							defer loading.Done()
							copy(target, data)
							in.spare <- data
						}()
					} else {
						copy(target, data)
						in.spare <- data
					}
				} else {
					p = fmt.Appendf(p[:start], "gap %s %d %d %d 0 %d 1 1\n", src.Name, src.Epoch, i, pts, src.OffsetNS)
				}
				continue
			}
			var n int
			if packed := feeds[j].packed; len(packed) > 0 {
				n = copy(dst, packed[i%len(packed)])
			} else {
				if err := media(feeds[j].video, dst[rows.Overhead():size], src.Loop); err != nil {
					return nil, fmt.Errorf("%s video: %w", src.Name, err)
				}
				n = rows.Pack(dst)
			}
			if err := media(feeds[j].audio, dst[n:n+sound], src.Loop); err != nil {
				return nil, fmt.Errorf("%s audio: %w", src.Name, err)
			}
			p = p[:at+n+sound]
			continue
		}
		audio := at
		if clip == nil {
			audio += s.Width * s.Height * 4
		}
		p = p[:audio+48000/s.FPS*4]
		if in := feeds[j].inlet; in != nil {
			if !in.copyFrame(uint64(i), p[at:]) {
				p = fmt.Appendf(p[:start], "gap %s %d %d %d 0 %d 1 1\n", src.Name, src.Epoch, i, pts, src.OffsetNS)
			}
			continue
		}
		// Descriptors are packed in show order. Each reader owns only the
		// bytes between its descriptor and the next one until Wait returns.
		video, sound := p[at:audio:audio], p[audio:len(p):len(p)]
		load := func() {
			if clip == nil {
				if err := media(feeds[j].video, video, src.Loop); err != nil {
					failures[j] = fmt.Errorf("%s video: %w", src.Name, err)
					return
				}
			}
			if err := media(feeds[j].audio, sound, src.Loop); err != nil {
				failures[j] = fmt.Errorf("%s audio: %w", src.Name, err)
			}
		}
		if len(video) >= 1<<20 && len(feeds) > 1 {
			loading.Add(1)
			go func() { defer loading.Done(); load() }()
		} else {
			load()
		}
	}
	loading.Wait()
	for _, err := range failures {
		if err != nil {
			return nil, err
		}
	}
	return p, nil
}
