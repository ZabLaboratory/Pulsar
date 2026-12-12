package main

import (
	"crypto/subtle"
	"math"
	"time"
)

// A successful handshake is insufficient. Media is accepted only after
// connect, createStream and an authenticated publish on the assigned stream.
func (c *wire) acceptPublisher(token string) error {
	if err := c.SetDeadline(time.Now().Add(15 * time.Second)); err != nil {
		return err
	}
	if err := c.handshake(true); err != nil {
		return err
	}
	if err := c.control(1, chunkOut); err != nil {
		return err
	}
	if err := c.control(5, window); err != nil {
		return err
	}
	if err := c.send(message{kind: 6, data: append(be.AppendUint32(nil, window), 2)}); err != nil {
		return err
	}
	connected, created := false, false
	for {
		m, err := c.next()
		if err != nil {
			return err
		}
		if m.kind != 20 && m.kind != 17 {
			return errProtocol
		}
		v, err := commandValues(m)
		if err != nil {
			return err
		}
		txn := v[1].(float64)
		switch v[0] {
		case "connect":
			if connected {
				return errProtocol
			}
			connected = true
			err = c.command(0, "_result", txn, object{"fmsVer": "FMS/3,5,7,7009", "capabilities": 31.0},
				object{"level": "status", "code": "NetConnection.Connect.Success", "description": "Connected", "objectEncoding": 0.0})
		case "releaseStream", "FCPublish":
			err = c.command(0, "_result", txn, nil, nil)
		case "createStream":
			if !connected || created {
				return errProtocol
			}
			created = true
			err = c.command(0, "_result", txn, nil, 1.0)
		case "publish":
			if !created || m.stream != 1 || len(v) < 4 {
				return errProtocol
			}
			presented, _ := v[3].(string)
			if token == "" || subtle.ConstantTimeCompare([]byte(presented), []byte(token)) != 1 {
				_ = c.command(1, "onStatus", 0, nil, object{"level": "error", "code": "NetStream.Publish.BadName", "description": "Invalid ingest token"})
				return errProtocol
			}
			if err = c.command(1, "onStatus", 0, nil, object{"level": "status", "code": "NetStream.Publish.Start", "description": "Publishing"}); err != nil {
				return err
			}
			c.limit = max24
			return c.SetDeadline(time.Time{})
		}
		if err != nil {
			return err
		}
	}
}

func (c *wire) publish(app, target, key string) (uint32, error) {
	if err := c.SetDeadline(time.Now().Add(10 * time.Second)); err != nil {
		return 0, err
	}
	if err := c.handshake(false); err != nil {
		return 0, err
	}
	if err := c.control(1, chunkOut); err != nil {
		return 0, err
	}
	if err := c.command(0, "connect", 1, object{"app": app, "tcUrl": target, "flashVer": "FMLE/3.0 (compatible; Theseus)", "type": "nonprivate"}); err != nil {
		return 0, err
	}
	var stream uint32
	connected := false
	for {
		m, err := c.next()
		if err != nil {
			return 0, err
		}
		if m.kind != 20 && m.kind != 17 {
			continue
		}
		v, err := commandValues(m)
		if err != nil {
			return 0, err
		}
		switch v[0] {
		case "_error":
			return 0, errProtocol
		case "_result":
			if v[1] == 1.0 && !connected {
				connected = true
				err = c.command(0, "createStream", 2, nil)
			} else if v[1] == 2.0 && connected && stream == 0 && len(v) >= 4 {
				id, ok := v[3].(float64)
				if !ok || id < 1 || id > math.MaxUint32 || math.Trunc(id) != id {
					return 0, errProtocol
				}
				stream = uint32(id)
				err = c.command(stream, "publish", 0, nil, key, "live")
			}
		case "onStatus":
			if len(v) < 4 {
				return 0, errProtocol
			}
			info, _ := v[3].(object)
			if info["level"] == "error" {
				return 0, errProtocol
			}
			if stream != 0 && info["code"] == "NetStream.Publish.Start" {
				return stream, c.SetDeadline(time.Time{})
			}
		}
		if err != nil {
			return 0, err
		}
	}
}

func (c *wire) monitor() error {
	for {
		m, err := c.next()
		if err != nil {
			return err
		}
		if m.kind != 20 && m.kind != 17 {
			continue
		}
		v, err := commandValues(m)
		if err != nil {
			return err
		}
		if v[0] == "_error" || v[0] == "close" {
			return errProtocol
		}
		if v[0] == "onStatus" && len(v) >= 4 {
			info, _ := v[3].(object)
			if info["level"] == "error" || info["code"] == "NetStream.Unpublish.Success" {
				return errProtocol
			}
		}
	}
}
