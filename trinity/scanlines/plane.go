// Package scanlines supplies the lossless Studio gateway video plane.
package scanlines

import (
	"bytes"
	"encoding/binary"
	"errors"
	"math/bits"
)

// Each frame is independent. A set bit supplies one literal scanline, a
// clear bit refers to the previous row of *this* picture. No temporal state
// is needed for cuts, gaps, or restarting a worker at a checkpoint.
type Plane struct{ stride, height int }

// New validates the Studio canvas. A zero Plane disables packing.
func New(width, height int) (Plane, error) {
	if width < 8 || height < 4 || width > 4096 || height > 2160 || width%8 != 0 || height%4 != 0 {
		return Plane{}, errors.New("invalid scanline dimensions")
	}
	return Plane{width * 4, height}, nil
}

// Overhead is the reserved prefix before the incoming BGRA bytes.
func (s Plane) Overhead() int {
	if s.height == 0 {
		return 0
	}
	return 4 + (s.height+7)/8
}

// Capacity includes the bitmap and every possible literal.
func (s Plane) Capacity() int { return s.Overhead() + s.stride*s.height }

// Pack rewrites the input in place and returns the encoded byte count.
// Pass a buffer of at least Capacity bytes, or Pack returns zero.
// The caller reads the complete BGRA picture after the reserved prefix.
// The packed destination never overtakes the row being examined.
func (s Plane) Pack(b []byte) int {
	if s.height == 0 || len(b) < s.Capacity() {
		return 0
	}
	start := s.Overhead()
	clear(b[:start])
	dst := start
	var prev []byte
	for y := 0; y < s.height; y++ {
		at := start + y*s.stride
		row := b[at : at+s.stride]
		if bytes.Equal(prev, row) {
			continue
		}
		b[4+y/8] |= 1 << uint(y%8)
		if dst != at {
			copy(b[dst:], row)
		}
		prev = b[dst : dst+s.stride]
		dst += s.stride
	}
	binary.LittleEndian.PutUint32(b, uint32(dst))
	return dst
}

// Length validates the first complete plane and permits trailing audio.
func (s Plane) Length(b []byte) (int, error) {
	start := s.Overhead()
	if start < 5 || len(b) < start || b[4]&1 == 0 || b[start-1]>>uint((s.height-1)%8+1) != 0 {
		return 0, errors.New("invalid scanline bitmap")
	}
	n := start
	for _, mask := range b[4:start] {
		n += bits.OnesCount8(mask) * s.stride
	}
	if n > len(b) || n != int(binary.LittleEndian.Uint32(b)) {
		return 0, errors.New("invalid scanline length")
	}
	return n, nil
}

// Expand decodes a validated plane into a disjoint, full BGRA buffer.
// Call Length first and keep the input unchanged until Expand returns.
func (s Plane) Expand(dst, b []byte) {
	at := s.Overhead()
	for y := 0; y < s.height; y++ {
		if b[4+y/8]&(1<<uint(y%8)) != 0 {
			at += s.stride
		}
		copy(dst[y*s.stride:], b[at-s.stride:at])
	}
}
