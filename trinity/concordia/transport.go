package main

import (
	"bufio"
	"bytes"
	"encoding/binary"
	"errors"
	"fmt"
	"io"
)

var be = binary.BigEndian

const tsWrap int64 = 1 << 33

func unwrap(v, ref int64) int64 { return ref + ((v - ref + tsWrap/2) & (tsWrap - 1)) - tsWrap/2 }
func ticksUS(v int64) int64     { return (v/90000)*1000000 + v%90000*100/9 }
func usTicks(v int64) int64 {
	if v < 0 {
		return -usTicks(-v)
	}
	return (v/100)*9 + (v%100*9+50)/100
}

// Annex B start codes may have three or four bytes. Parameter sets alone
// are never random access pictures. HEVC requires a valid temporal_id_plus1.
func randomAccess(codec string, p []byte) bool {
	for {
		i := bytes.Index(p, []byte{0, 0, 1})
		if i < 0 || i+4 >= len(p) {
			return false
		}
		p = p[i+3:]
		if p[0]&128 != 0 {
			continue
		}
		switch codec {
		case "h264":
			if p[0]&31 == 5 && p[0]&0x60 != 0 && p[1]&0x80 != 0 {
				return true
			}
		case "hevc":
			t := p[0] >> 1 & 63
			if len(p) >= 3 && t >= 16 && t <= 21 && p[1]&7 != 0 && p[2]&0x80 != 0 {
				return true
			}
		}
	}
}

func crc32mpeg(p []byte) uint32 {
	crc := uint32(0xffffffff)
	for _, b := range p {
		crc ^= uint32(b) << 24
		for range 8 {
			if crc>>31 != 0 {
				crc = crc<<1 ^ 0x04c11db7
			} else {
				crc <<= 1
			}
		}
	}
	return crc
}

type mux struct {
	codec string
	audio bool
	cc    map[uint16]byte
	reset bool
}

func (m *mux) packet(dst []byte, pid uint16, first bool, p []byte, flags byte, pcr int64) []byte {
	var b [188]byte
	count, exists := m.cc[pid]
	b[0] = 0x47
	b[1] = byte(pid >> 8)
	b[2] = byte(pid)
	b[3] = 16 | count
	m.cc[pid] = (count + 1) & 15
	if first {
		b[1] |= 64
	}
	if !exists && m.reset {
		flags |= 0x80
	}
	pad := 184 - len(p)
	if pad > 0 {
		b[3] |= 32
		b[4] = byte(pad - 1)
		if pad > 1 {
			b[5] = flags
			for i := 6; i < 4+pad; i++ {
				b[i] = 255
			}
		}
		if flags&16 != 0 {
			be.PutUint32(b[6:], uint32(pcr>>1))
			b[10] = byte(pcr<<7) | 126
			b[11] = 0
		}
	}
	copy(b[4+pad:], p)
	return append(dst, b[:]...)
}
func (m *mux) tables() []byte {
	if m.cc == nil {
		m.cc = map[uint16]byte{}
	}
	pat := []byte{0, 0xb0, 13, 0, 1, 0xc1, 0, 0, 0, 1, 0xf0, 0}
	stream := byte(0x1b)
	if m.codec == "hevc" {
		stream = 0x24
	}
	pmt := []byte{2, 0xb0, 18, 0, 1, 0xc1, 0, 0, 0xe1, 0, 0xf0, 0, stream, 0xe1, 0, 0xf0, 0}
	if m.audio {
		pmt = append(pmt, 0x0f, 0xe1, 1, 0xf0, 0)
		pmt[2] += 5
	}
	section := func(p []byte) []byte { return append([]byte{0}, be.AppendUint32(p, crc32mpeg(p))...) }
	return m.packet(m.packet(nil, 0, true, section(pat), 0, 0), 0x1000, true, section(pmt), 0, 0)
}
func stamp(prefix byte, v int64) []byte {
	return []byte{prefix<<4 | byte(v>>29)&14 | 1, byte(v >> 22), byte(v>>14)&254 | 1, byte(v >> 7), byte(v<<1) | 1}
}
func (m *mux) encode(a sample) []byte {
	pid, id := uint16(256), byte(0xe0)
	if a.Track == "audio" {
		pid, id = 257, 0xc0
	}
	pts, dts := usTicks(a.PTS), usTicks(a.decodeTime())
	h := []byte{0, 0, 1, id, 0, 0, 0x80, 0x80, 5}
	if pts == dts {
		h = append(h, stamp(2, pts)...)
	} else {
		h[7], h[8] = 0xc0, 10
		h = append(h, stamp(3, pts)...)
		h = append(h, stamp(1, dts)...)
	}
	if a.Track == "audio" {
		be.PutUint16(h[4:], uint16(len(h)-6+len(a.Payload)))
	}
	data := append(h, a.Payload...)
	out := make([]byte, 0, (len(data)/184+2)*188)
	for first := true; len(data) > 0; first = false {
		room := 184
		var flags byte
		if first && pid == 256 {
			room = 176
			flags = 16
			if randomAccess(m.codec, a.Payload) {
				flags |= 64
			}
		} else if first && m.reset {
			room = 182
		}
		n := min(room, len(data))
		out = m.packet(out, pid, first, data[:n], flags, dts)
		data = data[n:]
	}
	return out
}

func parseStamp(p []byte) int64 {
	return int64(p[0]&14)<<29 | int64(p[1])<<22 | int64(p[2]&254)<<14 | int64(p[3])<<7 | int64(p[4]>>1)
}

type pes struct {
	track  string
	cc     byte
	seen   bool
	buf    []byte
	broken bool
}
type parser struct {
	codec   string
	audio   bool
	pids    map[uint16]*pes
	clock   int64
	started bool
	emit    func(sample) error
	lost    func(string, string) error
}

func (p *parser) finish(x *pes) error {
	data := x.buf
	x.buf = nil
	if len(data) == 0 {
		return nil
	}
	if len(data) < 14 || data[7]&128 == 0 || data[8] < 5 {
		return p.lost(x.track, "no_pts_drop")
	}
	size := int(be.Uint16(data[4:]))
	if size != 0 {
		if size+6 > len(data) {
			return p.lost(x.track, "truncated_pes")
		}
		data = data[:6+size]
	}
	if len(data) < 14 || 9+int(data[8]) >= len(data) {
		return p.lost(x.track, "bad_pes")
	}
	pts := parseStamp(data[9:])
	dts := pts
	hasDTS := data[7]&64 != 0
	if hasDTS {
		if data[8] < 10 {
			return p.lost(x.track, "bad_dts")
		}
		dts = parseStamp(data[14:])
	}
	if p.started {
		dts = unwrap(dts, p.clock)
	}
	p.clock = dts
	p.started = true
	a := sample{Track: x.track, PTS: ticksUS(unwrap(pts, dts)), Payload: data[9+int(data[8]):], Arrival: nowUS(), Reason: "none"}
	if hasDTS {
		v := ticksUS(dts)
		a.DTS = &v
	}
	if x.broken {
		a.Reason = "resync"
		x.broken = false
	}
	if x.track == "audio" {
		return p.audioFrames(a)
	}
	return p.emit(a)
}

// Preserve each AAC frame's actual sample count instead of dividing the
// previous PES duration by a varying number of ADTS frames.
func (p *parser) audioFrames(a sample) error {
	rates := [16]int64{96000, 88200, 64000, 48000, 44100, 32000, 24000, 22050, 16000, 12000, 11025, 8000, 7350}
	var samples int64
	for data := a.Payload; len(data) > 0; {
		if len(data) < 7 || data[0] != 255 || data[1]&0xf6 != 0xf0 {
			return p.lost("audio", "invalid_adts")
		}
		n := int(data[3]&3)<<11 | int(data[4])<<3 | int(data[5]>>5)
		rate := rates[data[2]>>2&15]
		if n < 7 || n > len(data) || rate == 0 {
			return p.lost("audio", "invalid_adts")
		}
		sub := a
		sub.Payload = data[:n]
		sub.PTS += samples * 1000000 / rate
		sub.DTS = nil
		samples += 1024 * int64((data[6]&3)+1)
		sub.Duration = a.PTS + samples*1000000/rate - sub.PTS
		if e := p.emit(sub); e != nil {
			return e
		}
		a.Reason = "none"
		data = data[n:]
	}
	return nil
}
func (p *parser) packet(b []byte) error {
	pid := be.Uint16(b[1:]) & 8191
	start := b[1]&64 != 0
	cc := b[3] & 15
	off := 4
	disc := false
	if b[3]&32 != 0 {
		off += 1 + int(b[4])
		if off > 188 {
			return p.lost("video", "invalid_adaptation")
		}
		disc = b[4] > 0 && b[5]&128 != 0
	}
	if b[3]&16 == 0 || off >= 188 {
		return nil
	}
	payload := b[off:]
	if start && len(payload) >= 4 && int(payload[0])+4 <= len(payload) {
		section := payload[1+int(payload[0]):]
		if section[0] == 2 && section[1]&0xf0 == 0xb0 {
			return p.checkPMT(section)
		}
	}
	x := p.pids[pid]
	if x == nil {
		if !start || len(payload) < 4 || !bytes.Equal(payload[:3], []byte{0, 0, 1}) {
			return nil
		}
		track := "video"
		id := payload[3]
		if id >= 0xc0 && id < 0xe0 && p.audio {
			track = "audio"
		} else if id < 0xe0 || id >= 0xf0 {
			return nil
		}
		for _, existing := range p.pids {
			if existing.track == track {
				return fmt.Errorf("multiple %s PIDs unsupported", track)
			}
		}
		x = &pes{track: track}
		p.pids[pid] = x
	}
	if x.seen && cc == x.cc && !disc {
		return nil
	}
	if b[1]&128 != 0 || x.seen && (cc != (x.cc+1)&15 || disc) {
		if start && disc {
			if e := p.finish(x); e != nil {
				return e
			}
		} else if e := p.lost(x.track, "ts_continuity"); e != nil {
			return e
		}
		x.buf = nil
		x.broken = true
	}
	x.seen = true
	x.cc = cc
	if b[1]&128 != 0 {
		return nil
	}
	if start {
		if e := p.finish(x); e != nil {
			return e
		}
		if len(payload) < 4 || !bytes.Equal(payload[:3], []byte{0, 0, 1}) {
			return p.lost(x.track, "bad_pes")
		}
	} else if x.buf == nil {
		return nil
	}
	if len(x.buf)+len(payload) > 4<<20 {
		x.buf = nil
		x.broken = true
		return p.lost(x.track, "oversize_drop")
	}
	x.buf = append(x.buf, payload...)
	return nil
}
func (p *parser) read(input io.Reader) error {
	p.pids = map[uint16]*pes{}
	r := bufio.NewReaderSize(input, 65536)
	var packet [188]byte
	for {
		b, e := r.ReadByte()
		if errors.Is(e, io.EOF) {
			break
		}
		if e != nil {
			return e
		}
		if b != 0x47 {
			if e = p.lost("video", "ts_resync"); e != nil {
				return e
			}
			for b != 0x47 {
				b, e = r.ReadByte()
				if e != nil {
					return e
				}
			}
		}
		packet[0] = b
		if _, e = io.ReadFull(r, packet[1:]); e != nil {
			return e
		}
		if e = p.packet(packet[:]); e != nil {
			return e
		}
	}
	for _, track := range []string{"video", "audio"} {
		for _, x := range p.pids {
			if x.track == track {
				if e := p.finish(x); e != nil {
					return e
				}
			}
		}
	}
	return nil
}

// The gateway accepts a single program with a compact one-packet PMT.
func (p *parser) checkPMT(section []byte) error {
	size := int(be.Uint16(section[1:])&4095) + 3
	if size < 16 || size > len(section) || crc32mpeg(section[:size]) != 0 {
		return errors.New("invalid or fragmented PMT")
	}
	end := size - 4
	pos := 12 + int(be.Uint16(section[10:])&4095)
	for pos < end {
		if pos+5 > end {
			return errors.New("invalid elementary stream descriptor")
		}
		kind := section[pos]
		if kind == 0x1b && p.codec != "h264" || kind == 0x24 && p.codec != "hevc" || kind == 0x02 || kind == 0x10 {
			return errors.New("declared video codec does not match PMT")
		}
		if p.audio && (kind == 0x03 || kind == 0x04 || kind == 0x11 || kind == 0x81) {
			return errors.New("expected ADTS AAC")
		}
		pos += 5 + int(be.Uint16(section[pos+3:])&4095)
	}
	if pos != end {
		return errors.New("invalid PMT descriptor length")
	}
	return nil
}
