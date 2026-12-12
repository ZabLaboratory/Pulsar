package main

import (
	"encoding/binary"
	"errors"
	"io"

	"pulsar.local/trinity/scanlines"
)

type rowMode struct{ scanlines.Plane }

func makeRows(w, h int) (rowMode, error) {
	plane, err := scanlines.New(w, h)
	return rowMode{plane}, err
}

func (s rowMode) split(b []byte, sound int, view bool) (int, error) {
	n, err := s.Length(b)
	if err != nil || len(b) < n+sound {
		return 0, errors.New("invalid packed Program")
	}
	tail := b[n+sound:]
	if view {
		l, err := s.Length(tail)
		if err != nil {
			return 0, err
		}
		tail = tail[l:]
	}
	if len(tail) != 0 {
		return 0, errors.New("unexpected packed output")
	}
	return n, nil
}

// Read an explicitly negotiated gateway plane without allocating from
// the peer's length. Truncated or invalid packets terminate this connection.
func (s rowMode) readSample(r io.Reader, b []byte) (int, error) {
	if _, err := io.ReadFull(r, b[:4]); err != nil {
		return 0, err
	}
	size := int(binary.LittleEndian.Uint32(b))
	if size < s.Overhead() || size > s.Capacity() {
		return 0, errors.New("invalid gateway plane size")
	}
	total := size + len(b) - s.Capacity()
	if _, err := io.ReadFull(r, b[4:total]); err != nil {
		return 0, err
	}
	if _, err := s.Length(b[:size]); err != nil {
		return 0, err
	}
	return total, nil
}
