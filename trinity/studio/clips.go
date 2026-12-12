package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"os"
)

// Only whole looping video clips that fit are admitted. PCM remains
// independently clocked. The exact catalog is retained alongside the show
// so a replacement cell and an offline rebuild can verify the same bytes.
func prepareClips(path string, s *Show, feeds []feed, budget int, rows rowMode) (bool, error) {
	if budget == 0 {
		return false, nil
	}
	pixels := 4 * s.Width * s.Height
	remaining := min(budget/(pixels+rows.Overhead()), 4096)
	if remaining == 0 {
		return false, errors.New("preload budget is smaller than one image")
	}
	var catalog *os.File
	seen := make(map[[32]byte]bool)
	defer func() {
		if catalog != nil {
			catalog.Close()
		}
	}()
	var image []byte
	for i, src := range s.Sources {
		f := feeds[i].video
		if !src.Loop || f == nil {
			continue
		}
		stat, err := f.Stat()
		if err != nil {
			return false, err
		}
		if !stat.Mode().IsRegular() || stat.Size() == 0 || stat.Size()%int64(pixels) != 0 || stat.Size() > int64(remaining*pixels) {
			continue
		}
		if catalog == nil {
			catalog, err = os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
			if err != nil {
				return false, err
			}
			image = make([]byte, pixels)
		}
		count := int(stat.Size() / int64(pixels))
		for tick := 0; tick < count; tick++ {
			if _, err = io.ReadFull(f, image); err != nil {
				return false, err
			}
			hash := sha256.Sum256(image)
			if !seen[hash] {
				if _, err = catalog.Write(image); err != nil {
					return false, err
				}
				seen[hash] = true
			}
			if rows.Overhead() != 0 {
				buf := make([]byte, rows.Capacity())
				copy(buf[rows.Overhead():], image)
				n := rows.Pack(buf)
				feeds[i].packed = append(feeds[i].packed, buf[:n])
			}
			feeds[i].clip = append(feeds[i].clip, hex.EncodeToString(hash[:]))
		}
		remaining -= count
	}
	if catalog == nil {
		return false, errors.New("no complete looping clip fits the preload budget")
	}
	if err := catalog.Sync(); err != nil {
		return false, err
	}
	err := catalog.Close()
	catalog = nil
	return true, err
}

// Only for entirely preloaded shows that omit file output. The exact
// receipt digest also covers PCM and multiview. Retain just the verified
// prefix used by the engine pipes. The render loop owns this FIFO and
// passes immutable slices to playout. Never recycle an evicted array.
type programStore struct {
	work             []byte
	size, next, hits int
	keys             []string
	frames           map[string][]byte
}

func newProgramStore(budget, size int) *programStore {
	count := min(64, budget/size)
	if count < 1 {
		return nil
	}
	return &programStore{size: size, keys: make([]string, count), frames: make(map[string][]byte, count)}
}

func (s *programStore) get(id string) []byte {
	p := s.frames[id]
	if p != nil {
		s.hits++
	}
	return p
}

func (s *programStore) save(id string, data []byte) []byte {
	pgm := bytes.Clone(data[:s.size])
	delete(s.frames, s.keys[s.next])
	s.keys[s.next] = id
	s.next = (s.next + 1) % len(s.keys)
	s.frames[id] = pgm
	return pgm
}
