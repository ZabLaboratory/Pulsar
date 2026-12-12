package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"math"
	"slices"
)

type contract struct{ avc, aac []byte }

func (c contract) equal(d contract) bool {
	return bytes.Equal(c.avc, d.avc) && bytes.Equal(c.aac, d.aac)
}

func (c contract) hash() string {
	h := sha256.New()
	h.Write(c.avc)
	h.Write([]byte{'|'})
	h.Write(c.aac)
	return hex.EncodeToString(h.Sum(nil))[:16]
}

// AVCDecoderConfigurationRecord with at least one SPS and PPS. Profile,
// resolution and parameter changes alter the strict byte-for-byte contract.
func validAVC(p []byte) bool {
	if len(p) < 12 || p[5] != 1 || p[9]&3 == 2 {
		return false
	}
	count := int(p[10] & 31)
	p = p[11:]
	for _, kind := range []byte{7, 8} {
		if kind == 8 {
			if len(p) == 0 {
				return false
			}
			count = int(p[0])
			p = p[1:]
		}
		if count == 0 {
			return false
		}
		for range count {
			if len(p) < 2 {
				return false
			}
			size := int(be.Uint16(p))
			p = p[2:]
			if size < 2 || size > len(p) || p[0]&31 != kind {
				return false
			}
			p = p[size:]
		}
	}
	return true
}

// Read the NAL lengths advertised by avcC. A keyframe flag or an SPS alone
// cannot establish a reference chain.
func avcPicture(p, avc []byte) (picture, idr bool) {
	if len(avc) < 10 || len(p) < 6 || p[1] != 1 {
		return false, false
	}
	width := int(avc[9]&3) + 1
	key := p[0]>>4 == 1
	for p = p[5:]; len(p) > 0; {
		if len(p) < width {
			return false, false
		}
		n := 0
		for _, b := range p[:width] {
			n = n*256 + int(b)
		}
		p = p[width:]
		if n < 1 || n > len(p) || p[0]&128 != 0 {
			return false, false
		}
		switch p[0] & 31 {
		case 1:
			picture = true
		case 5:
			picture = true
			idr = key
		}
		p = p[n:]
	}
	return picture, idr
}

// AAC-LC, 1024 samples per access unit. Silence payloads are complete FLV
// audio packets from FFmpeg's AAC encoder with mono or stereo anullsrc.
func aacFormat(p []byte) (rate int64, silence []byte) {
	if len(p) < 4 || p[2]>>3 != 2 || p[3]&4 != 0 {
		return 0, nil
	}
	switch (p[2]&7)<<1 | p[3]>>7 {
	case 3:
		rate = 48000
	case 4:
		rate = 44100
	default:
		return 0, nil
	}
	switch (p[3] >> 3) & 15 {
	case 1:
		return rate, []byte{0xaf, 1, 1, 0x18, 0x20, 7}
	case 2:
		return rate, []byte{0xaf, 1, 0x21, 0x10, 4, 0x60, 0x8c, 0x1c}
	default:
		return 0, nil
	}
}

// Forward only standard numeric fields. Private control, producer identifiers
// and arbitrary strings must never cross the destination boundary.
func publicMetadata(p []byte) []byte {
	fields, err := commandValues(message{kind: metadata, data: p})
	if err != nil || len(fields) < 3 || fields[0] != "@setDataFrame" || fields[1] != "onMetaData" {
		return nil
	}
	src, _ := fields[2].(object)
	safe := object{}
	for _, name := range []string{"width", "height", "framerate", "videocodecid", "audiocodecid", "audiosamplerate", "audiosamplesize", "videodatarate", "audiodatarate"} {
		if n, ok := src[name].(float64); ok && n > 0 && !math.IsInf(n, 0) {
			safe[name] = n
		}
	}
	if len(safe) == 0 {
		return nil
	}
	return appendAMF(appendAMF(appendAMF(nil, "@setDataFrame"), "onMetaData"), safe)
}

type sample struct{ ts, wall int64 }
type history []sample

func (h *history) push(ts, wall int64) {
	if len(*h) == 60 {
		copy(*h, (*h)[1:])
		*h = (*h)[:59]
	}
	*h = append(*h, sample{ts, wall})
}
func median(v []int64) int64 { slices.Sort(v); return v[len(v)/2] }

// Estimate the target time for the standby IDR separately for each track.
// Subtract wall time to cancel the unrelated encoder timestamp origins.
func aligned(ref, candidate history, idr uint32, age int64) (int64, bool) {
	if len(ref) == 0 || len(candidate) < 3 {
		return 0, false
	}
	a, b := make([]int64, 0, len(ref)), make([]int64, 0, len(candidate))
	for _, s := range ref {
		a = append(a, s.ts-s.wall)
	}
	recent := candidate[len(candidate)-1].wall - age
	for _, s := range candidate {
		if s.wall >= recent {
			b = append(b, s.wall-delta(uint32(s.ts), idr))
		}
	}
	if len(b) < 3 {
		return 0, false
	}
	return median(a) + median(b), true
}

func delta(ts, origin uint32) int64 { return int64(int32(ts - origin)) }
