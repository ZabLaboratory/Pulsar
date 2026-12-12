package main

import (
	"bufio"
	"crypto/rand"
	"encoding/binary"
	"io"
	"net"
	"sync"
	"time"
)

const (
	max24         = 0xffffff
	chunkOut      = 4096
	window        = 2500000
	audio    byte = 8
	video    byte = 9
	metadata byte = 18
)

type message struct {
	kind       byte
	ts, stream uint32
	data       []byte
}

type chunkStream struct {
	message
	length, used int
	delta        uint32
	extended     bool
}

// One reader, with independent chunk state for each CSID. Writes are also
// shared by the downstream media sender and the ping/ack reader.
type wire struct {
	net.Conn
	r                         *bufio.Reader
	w                         *bufio.Writer
	writeMu                   sync.Mutex
	streams                   map[int]*chunkStream
	chunkIn, allocated, limit int
	received, acked, ackEvery uint32
}

func newWire(c net.Conn) *wire {
	return &wire{Conn: c, r: bufio.NewReaderSize(c, 32768), w: bufio.NewWriterSize(c, 32768),
		streams: make(map[int]*chunkStream), chunkIn: 128, limit: 1 << 20}
}

func (c *wire) handshake(server bool) error {
	var mine, peer [1537]byte
	mine[0] = 3
	be.PutUint32(mine[1:], uint32(time.Now().Unix()))
	rand.Read(mine[9:])
	if !server {
		if _, err := c.Write(mine[:]); err != nil {
			return err
		}
	}
	if _, err := io.ReadFull(c.r, peer[:]); err != nil {
		return err
	}
	if peer[0] != 3 {
		return errProtocol
	}
	if server {
		if _, err := c.Write(mine[:]); err != nil {
			return err
		}
	}
	if _, err := c.Write(peer[1:]); err != nil {
		return err
	}
	_, err := io.ReadFull(c.r, peer[1:])
	return err
}

func (c *wire) send(m message) error {
	if len(m.data) > max24 {
		return errProtocol
	}
	id := byte(3)
	switch m.kind {
	case audio:
		id = 4
	case video:
		id = 6
	case metadata:
		id = 5
	case 1, 2, 3, 4, 5, 6:
		id = 2
	}
	c.writeMu.Lock()
	defer c.writeMu.Unlock()
	if err := c.SetWriteDeadline(time.Now().Add(5 * time.Second)); err != nil {
		return err
	}
	var b [16]byte
	be.PutUint32(b[:], min(m.ts, max24))
	b[0] = id
	be.PutUint32(b[4:], uint32(len(m.data))<<8|uint32(m.kind))
	binary.LittleEndian.PutUint32(b[8:], m.stream)
	n := 12
	for {
		if m.ts >= max24 {
			be.PutUint32(b[n:], m.ts)
			n += 4
		}
		if _, err := c.w.Write(b[:n]); err != nil {
			return err
		}
		sz := min(len(m.data), chunkOut)
		if _, err := c.w.Write(m.data[:sz]); err != nil {
			return err
		}
		if sz == len(m.data) {
			return c.w.Flush()
		}
		m.data = m.data[sz:]
		b[0] = id | 0xc0
		n = 1
	}
}

func (c *wire) command(stream uint32, name string, txn float64, args ...any) error {
	p := appendAMF(appendAMF(nil, name), txn)
	for _, v := range args {
		p = appendAMF(p, v)
	}
	return c.send(message{kind: 20, stream: stream, data: p})
}

func (c *wire) read(p []byte) error {
	n, err := io.ReadFull(c.r, p)
	c.received += uint32(n)
	return err
}

func read24(p []byte) uint32 { return uint32(p[0])<<16 | uint32(p[1])<<8 | uint32(p[2]) }

func (c *wire) chunk() (*chunkStream, error) {
	var b [11]byte
	if err := c.read(b[:1]); err != nil {
		return nil, err
	}
	form, id := b[0]>>6, int(b[0]&63)
	if id <= 1 {
		if err := c.read(b[:id+1]); err != nil {
			return nil, err
		}
		id = 64 + int(b[0]) + id*int(b[1])*256
	}
	s := c.streams[id]
	if s == nil {
		if form != 0 || len(c.streams) >= 64 {
			return nil, errProtocol
		}
		s = &chunkStream{}
		c.streams[id] = s
	}
	if form != 3 {
		if s.data != nil {
			return nil, errProtocol
		} // require an Abort before replacing a partial message
		if err := c.read(b[:[3]int{11, 7, 3}[form]]); err != nil {
			return nil, err
		}
		s.delta = read24(b[:])
		s.extended = s.delta == max24
		if form < 2 {
			s.length = int(read24(b[3:]))
			s.kind = b[6]
		}
		if form == 0 {
			s.stream = binary.LittleEndian.Uint32(b[7:])
		}
	}
	if s.extended {
		if err := c.read(b[:4]); err != nil {
			return nil, err
		}
		if form != 3 {
			s.delta = be.Uint32(b[:])
		}
	}
	if s.data == nil {
		if form == 0 {
			s.ts = s.delta
		} else {
			s.ts += s.delta
		}
		if s.length > c.limit || s.length+c.allocated > 2*c.limit {
			return nil, errProtocol
		}
		s.data = make([]byte, s.length)
		c.allocated += s.length
		s.used = 0
	}
	end := min(s.used+c.chunkIn, s.length)
	if err := c.read(s.data[s.used:end]); err != nil {
		return nil, err
	}
	s.used = end
	if c.ackEvery > 0 && c.received-c.acked >= c.ackEvery {
		c.acked = c.received
		if err := c.control(3, c.received); err != nil {
			return nil, err
		}
	}
	return s, nil
}

func (c *wire) control(kind byte, value uint32) error {
	return c.send(message{kind: kind, data: be.AppendUint32(nil, value)})
}

func (c *wire) next() (message, error) {
	for {
		s, err := c.chunk()
		if err != nil {
			return message{}, err
		}
		if s.used < s.length {
			continue
		}
		m := s.message
		c.allocated -= s.length
		s.data = nil
		if (m.kind == 1 || m.kind == 2 || m.kind == 5) && len(m.data) != 4 {
			return message{}, errProtocol
		}
		switch m.kind {
		case 1:
			size := be.Uint32(m.data)
			if size == 0 || size > 1<<24 {
				return message{}, errProtocol
			}
			c.chunkIn = int(size)
		case 2:
			if other := c.streams[int(be.Uint32(m.data))]; other != nil && other.data != nil {
				c.allocated -= other.length
				other.data = nil
			}
		case 3: // acknowledgment
		case 4:
			if len(m.data) == 6 && be.Uint16(m.data) == 6 {
				m.data[1] = 7
				if err := c.send(m); err != nil {
					return message{}, err
				}
			}
		case 5:
			c.ackEvery = be.Uint32(m.data)
		case 6:
			if len(m.data) != 5 {
				return message{}, errProtocol
			}
			if err := c.control(5, window); err != nil {
				return message{}, err
			}
		default:
			return m, nil
		}
	}
}
