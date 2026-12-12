package main

import (
	"context"
	"crypto/rand"
	"errors"
	"fmt"
	"math"
	"net"
	"slices"
	"time"
)

const (
	syncMsg   = 0
	delayReq  = 1
	followUp  = 8
	delayResp = 9
	announce  = 11
)

type ptp struct {
	kind, domain       byte
	id, requester      [10]byte
	seq, flags         uint16
	origin, correction int64
	gm                 [8]byte
}

func (m ptp) wire() []byte {
	size := 44
	if m.kind == delayResp {
		size = 54
	} else if m.kind == announce {
		size = 64
	}
	p := make([]byte, size)
	p[0], p[1], p[3], p[4] = m.kind, 2, byte(size), m.domain
	be.PutUint16(p[6:], m.flags)
	be.PutUint64(p[8:], uint64(m.correction<<16))
	copy(p[20:], m.id[:])
	be.PutUint16(p[30:], m.seq)
	p[32] = map[byte]byte{syncMsg: 0, delayReq: 1, followUp: 2, delayResp: 3, announce: 5}[m.kind]
	if m.kind == syncMsg || m.kind == followUp {
		p[33] = 253
	}
	be.PutUint16(p[34:], uint16((m.origin/1e9)>>32))
	be.PutUint32(p[36:], uint32(m.origin/1e9))
	be.PutUint32(p[40:], uint32(m.origin%1e9))
	if m.kind == delayResp {
		copy(p[44:], m.requester[:])
	}
	if m.kind == announce {
		copy(p[47:], []byte{128, 248, 254, 255, 255, 128})
		copy(p[53:], m.id[:8])
		p[63] = 160
	}
	return p
}
func parsePTP(p []byte) (ptp, bool) {
	var m ptp
	if len(p) < 44 || p[1]&15 != 2 {
		return m, false
	}
	n := int(be.Uint16(p[2:]))
	if n < 44 || n > len(p) {
		return m, false
	}
	m.kind = p[0] & 15
	m.domain = p[4]
	m.flags = be.Uint16(p[6:])
	m.seq = be.Uint16(p[30:])
	m.correction = int64(be.Uint64(p[8:])) >> 16
	copy(m.id[:], p[20:30])
	sec := int64(be.Uint16(p[34:]))<<32 | int64(be.Uint32(p[36:]))
	nano := int64(be.Uint32(p[40:]))
	if nano >= 1e9 || sec > (math.MaxInt64-nano)/1000000000 {
		return m, false
	}
	m.origin = sec*1e9 + nano
	switch m.kind {
	case announce:
		if n < 64 {
			return m, false
		}
		copy(m.gm[:], p[53:61])
	case delayResp:
		if n < 54 {
			return m, false
		}
		copy(m.requester[:], p[44:54])
	case syncMsg, followUp, delayReq:
	default:
		return m, false
	}
	return m, true
}

type virtualClock struct {
	base    time.Time
	origin  int64
	ppm     float64
	history []int64
}

func newClock() virtualClock {
	now := time.Now()
	return virtualClock{base: now, origin: now.UnixNano()}
}
func (v *virtualClock) at(t time.Time) int64 {
	return v.origin + int64(float64(t.Sub(v.base))*(1+v.ppm/1e6))
}
func (v *virtualClock) discipline(t1, t2, t3, t4 int64) (offset, delay int64, ok bool) {
	forward, back := t2-t1, t4-t3
	if forward > 4e9 || forward < -4e9 || back > 4e9 || back < -4e9 {
		return
	}
	offset = (forward - back) / 2
	delay = (forward + back) / 2
	if offset > 2e9 || offset < -2e9 || delay < 0 {
		return
	}
	now := time.Now()
	dt := max(0.01, now.Sub(v.base).Seconds())
	v.origin = v.at(now)
	v.base = now
	if offset > 1000000 || offset < -1000000 {
		v.origin -= offset
		v.history = nil
	} else {
		v.history = append(v.history, offset)
		if len(v.history) > 5 {
			v.history = v.history[1:]
		}
		a := slices.Clone(v.history)
		slices.Sort(a)
		median := a[len(a)/2]
		v.origin -= median / 2
		v.ppm = max(-500.0, min(500.0, v.ppm-0.04*float64(median)*dt/1000))
	}
	return offset, delay, true
}

type receivedPTP struct {
	m  ptp
	at time.Time
	ip net.IP
}

// Without --allow-remote, use loopback unicast only. The optional profile
// uses the standard multicast group on the interface owning --bind.
func clockSockets(ip net.IP, multi bool, port int) (*net.UDPConn, error) {
	if !multi {
		return net.ListenUDP("udp4", &net.UDPAddr{IP: ip, Port: port})
	}
	ifaces, e := net.Interfaces()
	if e != nil {
		return nil, e
	}
	for _, iface := range ifaces {
		addrs, _ := iface.Addrs()
		for _, addr := range addrs {
			host, _, _ := net.ParseCIDR(addr.String())
			if ip.Equal(host) {
				return net.ListenMulticastUDP("udp4", &iface, &net.UDPAddr{IP: net.IPv4(224, 0, 1, 129), Port: port})
			}
		}
	}
	return nil, errors.New("no interface owns --bind")
}
func ptpRun(ctx context.Context, cmd string, c options) (any, error) {
	master := cmd == "ptp-master"
	ip := net.ParseIP(c.bind)
	multi := !ip.IsLoopback()
	dest := net.ParseIP("127.0.0.1")
	if multi {
		dest = net.IPv4(224, 0, 1, 129)
	}
	base := 319
	if c.port != 0 {
		base = c.port
	}
	if base < 1 || base > 65534 {
		return nil, errors.New("invalid PTP event port")
	}
	event, e := clockSockets(ip, multi, base)
	if e != nil {
		return nil, e
	}
	defer event.Close()
	general, e := clockSockets(ip, multi, base+1)
	if e != nil {
		return nil, e
	}
	defer general.Close()
	var id [10]byte
	rand.Read(id[:8])
	id[9] = 1
	domain := byte(c.domain)
	rx := make(chan receivedPTP, 64)
	for _, socket := range []*net.UDPConn{event, general} {
		go func() {
			var data [2048]byte
			for {
				n, from, err := socket.ReadFromUDP(data[:])
				at := time.Now()
				if err != nil {
					return
				}
				m, ok := parsePTP(data[:n])
				if !ok || m.id == id || m.domain != domain || (!multi && !from.IP.IsLoopback()) {
					continue
				}
				select {
				case rx <- receivedPTP{m, at, from.IP}:
				case <-ctx.Done():
					return
				}
			}
		}()
	}
	send := func(s *net.UDPConn, addr net.IP, port int, m ptp) error {
		m.domain = domain
		m.id = id
		_, err := s.WriteToUDP(m.wire(), &net.UDPAddr{IP: addr, Port: port})
		return err
	}
	tick := time.NewTicker(125 * time.Millisecond)
	defer tick.Stop()
	clock := newClock()
	out := object{"clock_domain": fmt.Sprintf("ptp-soft:%d", domain), "mode": cmd, "timestamping": "userspace"}
	var seq uint16
	var pending receivedPTP
	var t1, t2, t3 int64
	var owner [10]byte
	var last time.Time
	var samples int
	for {
		select {
		case <-ctx.Done():
			out["samples"] = samples
			out["frequency_ppm"] = clock.ppm
			if samples == 0 {
				return out, errors.New("no PTP samples")
			}
			return out, nil
		case <-tick.C:
			if !master {
				continue
			}
			seq++
			origin := time.Now().UnixNano()
			if e = send(event, dest, base, ptp{kind: syncMsg, seq: seq, flags: 0x200}); e != nil {
				return out, e
			}
			if e = send(general, dest, base+1, ptp{kind: followUp, seq: seq, origin: origin}); e != nil {
				return out, e
			}
			if seq%8 == 1 {
				if e = send(general, dest, base+1, ptp{kind: announce, seq: seq / 8}); e != nil {
					return out, e
				}
			}
			samples++
		case pkt := <-rx:
			m := pkt.m
			if master {
				if m.kind == delayReq && time.Since(last) > 20*time.Millisecond {
					last = time.Now()
					if e = send(general, pkt.ip, base+1, ptp{kind: delayResp, seq: m.seq, requester: m.id, origin: pkt.at.UnixNano()}); e != nil {
						return out, e
					}
				}
				continue
			}
			switch m.kind {
			case announce:
				out["grandmaster_id"] = fmt.Sprintf("%x", m.gm)
			case syncMsg:
				pending = pkt
				if m.flags&0x200 != 0 {
					continue
				}
				fallthrough
			case followUp:
				if pending.at.IsZero() || pending.m.id != m.id || pending.m.seq != m.seq || !pkt.ip.Equal(pending.ip) || time.Since(last) < 20*time.Millisecond {
					continue
				}
				t1 = m.origin + m.correction
				if m.kind == followUp {
					t1 += pending.m.correction
				}
				t2 = clock.at(pending.at)
				owner = m.id
				pending = receivedPTP{}
				seq++
				last = time.Now()
				t3 = clock.at(last)
				if e = send(event, pkt.ip, base, ptp{kind: delayReq, seq: seq, origin: t3}); e != nil {
					return out, e
				}
			case delayResp:
				if t3 == 0 || m.id != owner || seq != m.seq || m.requester != id {
					continue
				}
				off, d, ok := clock.discipline(t1, t2, t3, m.origin-m.correction)
				t3 = 0
				if ok {
					samples++
					out["offset_ns"] = off
					out["mean_path_delay_ns"] = d
				}
			}
		}
	}
}
