package main

import (
	"context"
	"crypto/rand"
	"errors"
	"fmt"
	"io"
	"net"
	"os"
	"time"
)

type videoFormat struct{ w, h, depth, fps int }

func (f videoFormat) group() int { return f.depth / 2 }
func (f videoFormat) line() int  { return f.w / 2 * f.group() }
func (f videoFormat) size() int  { return f.h * f.line() }
func (f videoFormat) format() object {
	return object{"video": object{"standard": "ST2110-20", "sampling": "YCbCr-4:2:2", "width": f.w, "height": f.h, "fps": fmt.Sprintf("%d/1", f.fps), "depth": f.depth, "colorimetry": "BT709", "tcs": "SDR", "scan": "progressive", "rtp_clock_hz": 90000}}
}
func (f videoFormat) sdp(c options) string {
	addr := c.bind
	if net.ParseIP(addr).IsMulticast() {
		addr += "/64"
	}
	return fmt.Sprintf("v=0\r\no=- 0 0 IN IP4 %s\r\ns=concordia-2110\r\nc=IN IP4 %s\r\nt=0 0\r\nm=video %d RTP/AVP 96\r\na=rtpmap:96 raw/90000\r\na=fmtp:96 sampling=YCbCr-4:2:2; width=%d; height=%d; exactframerate=%d/1; depth=%d; TCS=SDR; colorimetry=BT709; PM=2110GPM; SSN=ST2110-20:2017;\r\na=ts-refclk:ptp=IEEE1588-2008:00-00-00-00-00-00-00-00:%d\r\na=mediaclk:direct=0\r\n", c.bind, addr, c.port, f.w, f.h, f.fps, f.depth, c.domain)
}
func ticks90(ns int64) int64 { return ns/100000*9 + ns%100000*9/100000 }
func nearNS(ts uint32, ref int64) int64 {
	ticks := ticks90(ref)
	ticks += int64(int32(ts - uint32(ticks)))
	return ticks/9*100000 + ticks%9*100000/9
}

// One progressive scan-line segment per RTP packet. RFC 4175 offsets are
// measured in pixels, and must align to a complete two-pixel pgroup.
func (f videoFormat) packetize(frame []byte, ts, ssrc uint32, seq *uint32, send func([]byte) error) error {
	if len(frame) != f.size() {
		return errors.New("incorrect frame size")
	}
	chunk := 1200 / f.group() * f.group()
	for pos := 0; pos < len(frame); {
		line, off := pos/f.line(), pos%f.line()
		n := min(chunk, f.line()-off)
		b := make([]byte, n+20)
		b[0], b[1] = 128, 96
		if pos+n == len(frame) {
			b[1] |= 128
		}
		be.PutUint16(b[2:], uint16(*seq))
		be.PutUint32(b[4:], ts)
		be.PutUint32(b[8:], ssrc)
		be.PutUint16(b[12:], uint16(*seq>>16))
		be.PutUint16(b[14:], uint16(n))
		be.PutUint16(b[16:], uint16(line))
		be.PutUint16(b[18:], uint16(off/f.group()*2))
		copy(b[20:], frame[pos:pos+n])
		if e := send(b); e != nil {
			return e
		}
		*seq++
		pos += n
	}
	return nil
}

type assembly struct {
	data  []byte
	seen  []bool
	count int
}
type videoReceiver struct {
	format                                 videoFormat
	frames                                 map[uint32]*assembly
	order                                  []uint32
	recent                                 []uint32
	locked                                 bool
	ssrc                                   uint32
	invalid, duplicate, wrongSSRC, dropped int
}

func (v *videoReceiver) feed(b []byte) ([]byte, uint32) {
	if len(b) < 20 || b[0] != 128 || b[1]&127 != 96 {
		v.invalid++
		return nil, 0
	}
	ts := be.Uint32(b[4:])
	ssrc := be.Uint32(b[8:])
	if v.locked && v.ssrc != ssrc {
		v.wrongSSRC++
		return nil, 0
	}
	for _, old := range v.recent {
		if ts == old {
			v.duplicate++
			return nil, 0
		}
	}
	f := v.format
	type span struct{ start, size int }
	var spans []span
	pos := 14
	total := 0
	for {
		if pos+6 > len(b) {
			v.invalid++
			return nil, 0
		}
		n, line, x := int(be.Uint16(b[pos:])), int(be.Uint16(b[pos+2:])), int(be.Uint16(b[pos+4:]))
		pixel := x & 32767
		if n == 0 || line >= f.h || pixel%2 != 0 || n%f.group() != 0 || pixel/2*f.group()+n > f.line() {
			v.invalid++
			return nil, 0
		}
		spans = append(spans, span{line*f.line() + pixel/2*f.group(), n})
		pos += 6
		total += n
		if x&32768 == 0 {
			break
		}
	}
	if total+pos != len(b) {
		v.invalid++
		return nil, 0
	}
	v.locked = true
	v.ssrc = ssrc
	if v.frames == nil {
		v.frames = map[uint32]*assembly{}
	}
	a := v.frames[ts]
	if a == nil {
		if len(v.order) >= 4 {
			delete(v.frames, v.order[0])
			v.order = v.order[1:]
			v.dropped++
		}
		a = &assembly{data: make([]byte, f.size()), seen: make([]bool, f.size()/f.group())}
		v.frames[ts] = a
		v.order = append(v.order, ts)
	}
	for _, seg := range spans {
		for i := seg.start / f.group(); i < (seg.start+seg.size)/f.group(); i++ {
			if a.seen[i] {
				v.duplicate++
				continue
			}
			a.seen[i] = true
			a.count++
			off := i * f.group()
			copy(a.data[off:off+f.group()], b[pos+off-seg.start:])
		}
		pos += seg.size
	}
	if a.count != len(a.seen) {
		return nil, 0
	}
	delete(v.frames, ts)
	for i, t := range v.order {
		if t == ts {
			v.order = append(v.order[:i], v.order[i+1:]...)
			break
		}
	}
	v.recent = append(v.recent, ts)
	if len(v.recent) > 8 {
		v.recent = v.recent[1:]
	}
	return a.data, ts
}
func videoRun(ctx context.Context, cmd string, c options, path string) (any, error) {
	f := videoFormat{c.width, c.height, c.depth, c.fps}
	if f.w < 2 || f.w%2 != 0 || f.w > 7680 || f.h < 1 || f.h > 4320 || f.fps < 1 || f.fps > 240 || (f.depth != 8 && f.depth != 10) || f.size() > 8<<20 || c.port < 1 || c.port > 65535 {
		return nil, errors.New("invalid or oversized ST 2110 profile")
	}
	addr := &net.UDPAddr{IP: net.ParseIP(c.bind), Port: c.port}
	out := object{"sdp": f.sdp(c), "clock_domain": fmt.Sprintf("ptp-soft:%d", c.domain), "clock_locked": false}
	switch cmd {
	case "st2110-sdp":
		return out, nil
	case "st2110-send":
		socket, e := net.DialUDP("udp4", nil, addr)
		if e != nil {
			return nil, e
		}
		defer socket.Close()
		file := os.Stdin
		if c.input != "-" {
			file, e = os.Open(c.input)
			if e != nil {
				return nil, e
			}
			defer file.Close()
		}
		stop := context.AfterFunc(ctx, func() { file.Close() })
		defer stop()
		var id [4]byte
		rand.Read(id[:])
		var seq uint32
		frame := make([]byte, f.size())
		start := time.Now()
		sent := 0
		for ctx.Err() == nil {
			_, e = io.ReadFull(file, frame)
			if errors.Is(e, io.EOF) {
				break
			}
			if e != nil {
				return out, e
			}
			due := start.Add(time.Duration(sent) * time.Second / time.Duration(f.fps))
			select {
			case <-ctx.Done():
				return out, nil
			case <-time.After(time.Until(due)):
			}
			e = f.packetize(frame, uint32(ticks90(due.UnixNano())), be.Uint32(id[:]), &seq, func(b []byte) error { _, err := socket.Write(b); return err })
			if e != nil {
				return out, e
			}
			sent++
			out["sent_frames"] = sent
		}
		if sent == 0 {
			return out, errors.New("no full frame sent")
		}
		return out, nil
	}
	if !nameRE.MatchString(c.name) {
		return nil, errors.New("invalid --name")
	}
	var socket *net.UDPConn
	var e error
	if addr.IP.IsMulticast() {
		socket, e = net.ListenMulticastUDP("udp4", nil, addr)
	} else {
		socket, e = net.ListenUDP("udp4", addr)
	}
	if e != nil {
		return nil, e
	}
	defer socket.Close()
	socket.SetReadBuffer(8 << 20)
	s, e := openStore(path, c.frames, c.bytes)
	if e != nil {
		return nil, e
	}
	defer s.Close()
	ref, e := s.register(c.name, out["clock_domain"].(string), "rtp://"+addr.String(), f.format())
	if e != nil {
		return nil, e
	}
	out["source_id"] = ref.ID
	var buf [65536]byte
	v := videoReceiver{format: f}
	var count, seq, last int64
	for ctx.Err() == nil {
		socket.SetReadDeadline(time.Now().Add(100 * time.Millisecond))
		n, _, err := socket.ReadFromUDP(buf[:])
		now := time.Now()
		if err != nil {
			if errors.Is(err, os.ErrDeadlineExceeded) {
				continue
			}
			return out, err
		}
		data, ts := v.feed(buf[:n])
		if data == nil {
			continue
		}
		pts := nearNS(ts, now.UnixNano()) / 1000
		duration := int64(1000000 / f.fps)
		a := sample{Epoch: ref.Epoch, Track: "video", PTS: pts, Duration: duration, Payload: data, Arrival: now.UnixMicro(), Reason: "none"}
		var g *gap
		if count > 0 {
			delta := pts - last
			if delta <= 0 || delta > 30000000 {
				a.Epoch++
				a.Reason = "resync"
				g = &gap{ref.Epoch, seq - 1, -1, last, "resync", "video", ref.ID}
				seq = 0
			} else if delta*2 > 3*duration {
				miss := (delta+duration/2)/duration - 1
				g = &gap{ref.Epoch, seq - 1, miss, last + duration, "sequence_skip", "video", ref.ID}
				seq += miss
			}
		}
		a.Seq = seq
		if e = s.put(&ref, a, g); e != nil {
			return out, e
		}
		seq++
		count++
		last = pts
	}
	out["stored"] = count
	out["invalid_packets"] = v.invalid
	out["duplicate_groups"] = v.duplicate
	out["rejected_ssrc"] = v.wrongSSRC
	incomplete := v.dropped + len(v.frames)
	out["incomplete_frames"] = incomplete
	if incomplete > 0 {
		if e = addGap(s, gap{ref.Epoch, -1, int64(incomplete), 0, "incomplete_rtp", "video", ref.ID}); e != nil {
			return out, e
		}
	}
	if count == 0 {
		return out, errors.New("no complete frames received")
	}
	return out, nil
}
