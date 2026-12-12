package main

// Only RTMP commands are decoded. Script/data messages are relayed unchanged.
import (
	"bytes"
	"encoding/binary"
	"errors"
	"io"
	"math"
)

var errProtocol = errors.New("invalid or unsupported RTMP message")
var be = binary.BigEndian

type object map[string]any

// Encoding is restricted to the small set of values we send in commands.
func appendAMF(dst []byte, v any) []byte {
	switch x := v.(type) {
	case nil:
		return append(dst, 5)
	case string:
		if len(x) > 65535 {
			return append(be.AppendUint32(append(dst, 12), uint32(len(x))), x...)
		}
		return append(be.AppendUint16(append(dst, 2), uint16(len(x))), x...)
	case float64:
		return be.AppendUint64(append(dst, 0), math.Float64bits(x))
	case object:
		dst = append(dst, 3)
		for k, value := range x {
			dst = append(be.AppendUint16(dst, uint16(len(k))), k...)
			dst = appendAMF(dst, value)
		}
		return append(dst, 0, 0, 9)
	default:
		panic("unsupported outbound AMF type")
	}
}

type amfReader struct {
	*bytes.Reader
	remaining int
}

func (r *amfReader) str(long bool) (string, error) {
	var size uint32
	if long {
		if binary.Read(r, be, &size) != nil {
			return "", errProtocol
		}
	} else {
		var n uint16
		if binary.Read(r, be, &n) != nil {
			return "", errProtocol
		}
		size = uint32(n)
	}
	if size > uint32(r.Len()) {
		return "", errProtocol
	}
	b := make([]byte, size)
	_, err := io.ReadFull(r, b)
	return string(b), err
}

func (r *amfReader) value(depth int) (any, error) {
	r.remaining--
	if depth > 32 || r.remaining < 0 {
		return nil, errProtocol
	}
	kind, err := r.ReadByte()
	if err != nil {
		return nil, errProtocol
	}
	switch kind {
	case 0:
		var v float64
		err = binary.Read(r, be, &v)
		return v, err
	case 1:
		v, e := r.ReadByte()
		return v != 0, e
	case 2, 12:
		return r.str(kind == 12)
	case 3, 8:
		if kind == 8 {
			var count uint32 // ECMA array length is advisory.
			if binary.Read(r, be, &count) != nil {
				return nil, errProtocol
			}
		}
		obj := object{}
		for {
			key, e := r.str(false)
			if e != nil {
				return nil, e
			}
			if key == "" {
				end, e := r.ReadByte()
				if e != nil {
					return nil, errProtocol
				}
				if end == 9 {
					return obj, nil
				}
				if r.UnreadByte() != nil {
					return nil, errProtocol
				}
			}
			val, e := r.value(depth + 1)
			if e != nil {
				return nil, e
			}
			obj[key] = val
		}
	case 5, 6:
		return nil, nil
	case 10:
		var n uint32
		if binary.Read(r, be, &n) != nil || n > uint32(r.remaining) {
			return nil, errProtocol
		}
		var a []any
		for range n {
			v, e := r.value(depth + 1)
			if e != nil {
				return nil, e
			}
			a = append(a, v)
		}
		return a, nil
	default:
		return nil, errProtocol
	}
}

func commandValues(m message) ([]any, error) {
	p := m.data
	if m.kind == 17 {
		if len(p) == 0 || p[0] != 0 {
			return nil, errProtocol
		}
		p = p[1:]
	}
	if len(p) > 1<<20 {
		return nil, errProtocol
	}
	r := amfReader{bytes.NewReader(p), 10000}
	var values []any
	for r.Len() > 0 {
		v, err := r.value(0)
		if err != nil {
			return nil, err
		}
		values = append(values, v)
	}
	if len(values) < 2 {
		return nil, errProtocol
	}
	if _, ok := values[0].(string); !ok {
		return nil, errProtocol
	}
	if _, ok := values[1].(float64); m.kind != metadata && !ok {
		return nil, errProtocol
	}
	return values, nil
}
