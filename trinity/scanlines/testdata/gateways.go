// Test-only loopback gateways for the Studio hardware probe. The generated
// feed is a switching chart with a varying background and a moving stripe.
// Each connection owns its timing and PCM. This is not a camera driver.
package main

import (
	"encoding/binary"
	"encoding/json"
	"fmt"
	"io"
	"net"
	"os"
	"path/filepath"
	"strconv"
	"time"

	"pulsar.local/trinity/scanlines"
)

const width, height, samples = 1920, 1080, 800

func send(listener net.Listener, frames, slot, bands int, root string) error {
	defer listener.Close()
	plane, err := scanlines.New(width, height)
	if err != nil {
		return err
	}
	f, err := os.Open(filepath.Join(root, fmt.Sprintf("c%d", slot)))
	if err != nil {
		return err
	}
	defer f.Close()
	sound, err := os.ReadFile(filepath.Join(root, fmt.Sprintf("a%d", slot)))
	if err != nil || len(sound) != samples*4 {
		return fmt.Errorf("invalid PCM for source %d", slot)
	}
	// A single immutable reference chart per socket. Generate the
	// counter on the packed top key without a media loop.
	temp := make([]byte, plane.Capacity())
	if _, err = io.ReadFull(f, temp[plane.Overhead():]); err != nil {
		return err
	}
	// Vary the middle channel at every band boundary away from the
	// identity strip. Keep the top key independent of the stress pattern.
	if bands > 1 && slot != 7 {
		raw := temp[plane.Overhead():]
		for y := 0; y < height; y++ {
			shade := byte((y * bands / height) % 24)
			for x := 400; x < width; x++ {
				raw[(y*width+x)*4+1] ^= shade
			}
		}
	}
	size := plane.Pack(temp)
	p := make([]byte, 8+size+len(sound))
	copy(p[8:], temp[:size])
	copy(p[8+size:], sound)
	c, err := listener.Accept()
	if err != nil {
		return err
	}
	defer c.Close()
	// Give Studio its eight frames of lookahead, then drive each socket
	// on an absolute clock. Never relabel or drop a sample after a stall.
	origin := time.Now()
	for tick := 0; tick < frames; tick++ {
		if tick >= 8 {
			time.Sleep(time.Until(origin.Add(time.Second * time.Duration(tick-7) / 60)))
		}
		binary.LittleEndian.PutUint64(p, uint64(tick))
		// Vary the blue channel over most of each chart, plus a moving vertical
		// stripe. Keep the sequence strip and the color sampling area intact.
		left := 400 + (tick*7+slot*73)%(width-464)
		for line := 8 + plane.Overhead(); line < len(p)-len(sound); line += width * 4 {
			for x := 400; x < width; x++ {
				p[line+4*x] = byte(10 + (tick+slot*3+x/48)%40)
			}
			for x := left; x < left+64; x++ {
				p[line+4*x] = 240
			}
		}
		if slot == 7 {
			// The fixture changes only at y=64 and y=96. Literal one
			// covers the full height of the counter. Sync, then 16 bits.
			if len(p) != 8+plane.Overhead()+3*width*4+len(sound) || p[12+64/8] != 1 || p[12+96/8] != 1 {
				return fmt.Errorf("unexpected key layout")
			}
			base := 8 + plane.Overhead() + width*4 + 64*4
			for pair := 0; pair < 17; pair++ {
				on := pair == 0 || (tick>>(pair-1))&1 != 0
				for x := 0; x < 64; x++ {
					shade := byte(0)
					if (x < 32) == on {
						shade = 255
					}
					at := base + 4*(pair*64+x)
					p[at], p[at+1], p[at+2], p[at+3] = shade, shade, shade, 255
				}
			}
		}
		if err = c.SetWriteDeadline(time.Now().Add(5 * time.Second)); err != nil {
			return err
		}
		n, err := c.Write(p)
		if err != nil {
			return fmt.Errorf("gateway %d tick %d: %w", slot, tick, err)
		}
		if n != len(p) {
			return io.ErrShortWrite
		}
	}
	return nil
}

func run() error {
	if len(os.Args) != 3 && len(os.Args) != 4 {
		return fmt.Errorf("expected fixture folder and frame count")
	}
	bands := 1
	if len(os.Args) == 4 {
		value, err := strconv.Atoi(os.Args[3])
		if err != nil || value < 1 || value > height {
			return fmt.Errorf("invalid band count")
		}
		bands = value
	}
	n, err := strconv.Atoi(os.Args[2])
	if err != nil || n < 1 || n > 60000 {
		return fmt.Errorf("invalid frame count")
	}
	addresses := make([]string, 8)
	done := make(chan error, len(addresses))
	for j := range addresses {
		listener, err := net.Listen("tcp4", "127.0.0.1:0")
		if err != nil {
			return err
		}
		addresses[j] = listener.Addr().String()
		go func() { done <- send(listener, n, j, bands, os.Args[1]) }()
	}
	if err = json.NewEncoder(os.Stdout).Encode(addresses); err != nil {
		return err
	}
	for range addresses {
		if err = <-done; err != nil {
			return err
		}
	}
	return nil
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
