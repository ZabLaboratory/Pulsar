package scanlines

import (
	"bytes"
	"encoding/binary"
	"math/rand"
	"testing"
)

func TestPlane(t *testing.T) {
	for _, h := range []int{4, 8, 12, 1080} {
		p, err := New(1920, h)
		if err != nil {
			t.Fatal(err)
		}
		src := make([]byte, p.Capacity()-p.Overhead())
		dst := make([]byte, len(src))
		b := make([]byte, p.Capacity()+5)
		rng := rand.New(rand.NewSource(12))
		for pattern := 0; pattern < 3; pattern++ {
			if pattern > 0 {
				rng.Read(src)
			}
			if pattern == 2 {
				for y := 1; y < h; y += 2 {
					copy(src[y*p.stride:], src[(y-1)*p.stride:y*p.stride])
				}
			}
			copy(b[p.Overhead():], src)
			n := p.Pack(b)
			if count, err := p.Length(b); count != n || err != nil {
				t.Fatal("length", count, n, err)
			}
			if pattern == 1 && n != p.Capacity() {
				t.Fatal("lost distinct rows")
			}
			if pattern == 0 && n != p.Overhead()+p.stride {
				t.Fatal("failed to combine equal rows")
			}
			p.Expand(dst, b[:n])
			if !bytes.Equal(src, dst) {
				t.Fatal("lossy plane", h, pattern)
			}
			if _, err := p.Length(b[:n-1]); err == nil {
				t.Fatal("truncation")
			}
			b[4] &^= 1
			if _, err := p.Length(b); err == nil {
				t.Fatal("missing row zero")
			}
			b[4] |= 1
			if h%8 != 0 {
				b[p.Overhead()-1] |= 128
				if _, err := p.Length(b); err == nil {
					t.Fatal("nonzero padding")
				}
				b[p.Overhead()-1] &^= 128
			}
			binary.LittleEndian.PutUint32(b, 0xffffffff)
			if _, err := p.Length(b); err == nil {
				t.Fatal("forged length")
			}
		}
		if p.Pack(b[:p.Capacity()-1]) != 0 {
			t.Fatal("short target")
		}
	}
	for _, bad := range [][2]int{{0, 4}, {8, 0}, {9, 8}, {4096, 2164}, {4104, 1080}} {
		if _, err := New(bad[0], bad[1]); err == nil {
			t.Fatal(bad)
		}
	}
}
