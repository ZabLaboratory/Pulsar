// Command pulsar-studio drives a private production cell or a mirrored pair.
// No network or third-party identity service is required.
package main

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"runtime"
	"strconv"
	"strings"
	"sync"
	"time"

	"pulsar.local/trinity/internal/playback"
)

type Source struct {
	Name, Video, Audio, Live string
	LiveRows                 bool
	OffsetNS                 int64
	Epoch                    int64
	Loop                     bool
}
type Cue struct {
	At, Program, Preview, Mix int
	Keys                      []int
	Gains                     []int
}
type Show struct {
	Width, Height, FPS, Frames, Ring, AgeMS int
	Multiview                               bool
	Sources                                 []Source
	Cues                                    []Cue
}
type options struct {
	lead                                     int
	hotFailover                              bool
	show, out, restore, restoreInputs, pipes string
	twin, pace, discard, control, portable   bool
	retain, rows, strict                     bool
	switchAt, replay, buffer, preload, reuse int
}
type arena struct {
	lead          int
	input         []byte
	stride, count int
	results       [][]byte
	close         func()
}
type feed struct {
	video, audio *os.File
	inlet        *inlet
	clip         []string
	packed       [][]byte
}

var validName = regexp.MustCompile("^[a-zA-Z0-9._-]{1,48}$")

func (c Cue) validate(n int) error {
	if c.Program < 0 || c.Program >= n || c.Preview < 0 || c.Preview >= n || c.Mix < 0 || c.Mix > 1000 || len(c.Keys) != 2 || len(c.Gains) != n {
		return errors.New("invalid buses, mix, keys or gain count")
	}
	for _, k := range c.Keys {
		if k < -1 || k >= n {
			return errors.New("invalid key")
		}
	}
	for _, g := range c.Gains {
		if g < 0 || g > 1000 {
			return errors.New("invalid gain")
		}
	}
	return nil
}
func (s Show) validate(o options) error {
	restore := o.restore != ""
	if restore && (o.control || o.twin && o.lead == 0) {
		return errors.New("restore excludes live controls and requires a commit lead with twin")
	}
	if o.restoreInputs != "" && (!restore || !o.twin || !o.rows || o.retain || o.preload != 0) {
		return errors.New("restore-inputs requires restore, twin and rows without retention or preload")
	}
	n := len(s.Sources)
	if s.Width < 8 || s.Width > 4096 || s.Width%8 != 0 || s.Height < 4 || s.Height > 2160 || s.Height%4 != 0 || s.FPS < 1 || s.FPS > 120 || 48000%s.FPS != 0 || n < 1 || n > 8 || s.Frames < 1 || s.Frames > 1<<40 || s.Ring < 2 || s.Ring > 240 || s.AgeMS < 0 || s.AgeMS > 60000 {
		return errors.New("invalid show format")
	}
	size := (s.Width*s.Height + 48000/s.FPS) * 4
	if (size+2048)*n+4096 > 128<<20 || size*n*s.Ring > 512<<20 {
		return errors.New("media budget exceeded")
	}
	names := map[string]bool{}
	for _, src := range s.Sources {
		if names[src.Name] || !validName.MatchString(src.Name) || src.Name == "-" || src.Name == "gap" || src.OffsetNS < 0 || src.OffsetNS > 60000000000 || src.Epoch < 0 {
			return errors.New("invalid or duplicate source")
		}
		if src.Live != "" {
			if restore && o.restoreInputs == "" || !validAddress(src.Live) || src.Loop || src.Video != "" || src.Audio != "" {
				return errors.New("invalid live source")
			}
		} else if src.LiveRows || src.Video == "" || src.Audio == "" {
			return errors.New("raw files required")
		}
		names[src.Name] = true
	}
	if restore {
		if len(s.Cues) != 0 {
			return errors.New("remove cues when reconstructing")
		}
	} else if len(s.Cues) == 0 || s.Cues[0].At != 0 {
		return errors.New("first cue must start at zero")
	}
	prev := -1
	for _, c := range s.Cues {
		if c.At <= prev || c.At >= s.Frames {
			return errors.New("cue outside show or out of order")
		}
		if err := c.validate(n); err != nil {
			return err
		}
		prev = c.At
	}
	return nil
}

func decode(input io.Reader, dst any) error {
	d := json.NewDecoder(input)
	d.DisallowUnknownFields()
	if err := d.Decode(dst); err != nil {
		return err
	}
	if d.Decode(new(any)) != io.EOF {
		return errors.New("trailing data")
	}
	return nil
}

// Live control is frame-addressed. A late command cannot silently move a cut.
func readControl(r io.Reader, n, frames int, dest chan<- Cue, fault chan<- error) {
	defer close(dest)
	sc := bufio.NewScanner(r)
	prev := 0
	for sc.Scan() {
		var c Cue
		if decode(bytes.NewReader(sc.Bytes()), &c) != nil || c.validate(n) != nil || c.At <= prev || c.At >= frames {
			fault <- errors.New("invalid live cue")
			return
		}
		dest <- c
		prev = c.At
	}
	if sc.Err() != nil {
		fault <- sc.Err()
	}
}

func appendCue(p []byte, c Cue) []byte {
	p = fmt.Appendf(p, "%d %d %d %d %d %d", c.At, c.Program, c.Preview, c.Mix, c.Keys[0], c.Keys[1])
	for j := 0; j < 8; j++ {
		g := 0
		if j < len(c.Gains) {
			g = c.Gains[j]
		}
		p = fmt.Appendf(p, " %d", g)
	}
	return append(p, '\n')
}

func media(f *os.File, b []byte, loop bool) error {
	_, err := io.ReadFull(f, b)
	if err == io.EOF && loop {
		if _, err = f.Seek(0, 0); err == nil {
			_, err = io.ReadFull(f, b)
		}
	}
	if err == io.EOF {
		return io.ErrUnexpectedEOF
	}
	return err
}

// Verify only the bytes we will publish, even if a recovering cell reuses its slot.
func snapshotDigest(b, source []byte) [32]byte {
	if len(b) < 1<<20 {
		if source != nil {
			copy(b, source)
		}
		return sha256.Sum256(b)
	}
	var leaves [256]byte
	var wg sync.WaitGroup
	for j := 0; j < 4; j++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			lo, hi := j*len(b)/4, (j+1)*len(b)/4
			if source != nil {
				copy(b[lo:hi], source[lo:hi])
			}
			sum := sha256.Sum256(b[lo:hi])
			hex.Encode(leaves[64*j:64*(j+1)], sum[:])
		}()
	}
	wg.Wait()
	return sha256.Sum256(leaves[:])
}

func response(r io.Reader, i int, format string, expected int, scratch []byte, shared *arena, verified *programStore, rows bool, received *time.Time) ([]byte, []byte, error) {
	if _, err := io.ReadFull(r, scratch[:4]); err != nil {
		return nil, nil, err
	}
	size := int(binary.LittleEndian.Uint32(scratch))
	if (shared == nil && !rows && size <= expected) || size > len(scratch) || (shared != nil && size > 12288) {
		return nil, nil, errors.New("bad output length")
	}
	if _, err := io.ReadFull(r, scratch[:size]); err != nil {
		return nil, nil, err
	}
	*received = time.Now()
	header, rest, ok := bytes.Cut(scratch[:size], []byte{'\n'})
	if rows {
		prefix := fmt.Sprintf("PGR5 %d %s ", i, format)
		if shared != nil && shared.lead > 0 {
			through := max(-1, i-shared.lead)
			prefix = fmt.Sprintf("PGQ5 %d %d %s ", through, i, format)
		}
		n, err := strconv.Atoi(strings.TrimPrefix(string(header), prefix))
		if !ok || !bytes.HasPrefix(header, []byte(prefix)) || err != nil || n < 1 || n > expected {
			return nil, nil, errors.New("invalid packed output length or format")
		}
		expected = n
	} else if !ok || string(header) != fmt.Sprintf("PGM5 %d %s", i, format) {
		return nil, nil, errors.New("incorrect frame or format")
	}
	receipt, b, ok := bytes.Cut(rest, []byte{'\n'})
	_, tail, found := bytes.Cut(receipt, []byte(";output="))
	key, _, marked := bytes.Cut(tail, []byte(";cursors;"))
	if !ok || !found || !marked || len(key) != sha256.Size*2 {
		return nil, nil, errors.New("invalid program digest")
	}
	valid := func(data, source []byte) bool {
		sum := snapshotDigest(data, source)
		return len(data) == expected && string(key) == hex.EncodeToString(sum[:])
	}
	if shared != nil && len(b) == 0 {
		// A hit selects the previously verified private Program and PCM
		// by the complete media digest. No mapped bytes are published.
		if verified != nil {
			if pgm := verified.get(string(key)); pgm != nil {
				return receipt, pgm, nil
			}
		}
		// Recovery may already be writing one slot. Hash a private snapshot.
		for _, candidate := range shared.results {
			if verified != nil {
				b = verified.work
			} else {
				b = scratch[12288 : 12288+expected]
			}
			if valid(b, candidate) {
				if verified != nil {
					b = verified.save(string(key), b)
				}
				return receipt, b, nil
			}
		}
	} else if shared == nil && valid(b, nil) {
		return receipt, b, nil
	}
	return nil, nil, errors.New("program digest mismatch")
}
func tool(name string) string {
	p, err := os.Executable()
	if err != nil {
		panic(err)
	}
	if runtime.GOOS == "windows" {
		name += ".exe"
	}
	return filepath.Join(filepath.Dir(p), "pulsar-"+name)
}

func run(o options) (err error) {
	if o.hotFailover && !o.twin {
		return errors.New("hot failover requires twin")
	}
	if o.out == "" || o.show == "" || o.switchAt < -1 || o.switchAt >= 0 && !o.twin || o.replay < 0 || o.replay > 4096 {
		return errors.New("invalid flags")
	}
	in, err := os.Open(o.show)
	if err != nil {
		return err
	}
	defer in.Close()
	var s Show
	if err = decode(io.LimitReader(in, 4<<20), &s); err != nil {
		return err
	}
	if stat, e := in.Stat(); e != nil || stat.Size() > 4<<20 {
		return errors.New("invalid manifest size")
	}
	if err = s.validate(o); err != nil {
		return err
	}
	if o.strict {
		if s.Width != 1920 || s.Height != 1080 || s.FPS != 60 {
			return errors.New("strict playout requires 1920x1080 at 60 fps")
		}
		o.pace = true
	}
	if o.lead < 0 || o.lead > 10 || o.lead > 0 && (o.lead >= s.Frames || o.buffer != 0 || !o.rows || !o.pace || !o.twin || o.portable || runtime.GOOS != "windows") {
		return errors.New("commit lead requires 1..10 frames, a longer paced Windows show, mapped rows, twin and no file buffer")
	}
	if o.switchAt >= s.Frames || o.control && len(s.Cues) != 1 {
		return errors.New("invalid switch or control schedule")
	}
	if o.reuse < 0 || o.reuse > 256 || o.reuse > 0 && o.preload == 0 {
		return errors.New("render cache requires preload and 0..256 MiB")
	}
	if o.preload < 0 || o.preload > 256 {
		return errors.New("preload must be 0..256 MiB")
	}
	if o.buffer < 0 || o.buffer > 16 || o.buffer > s.Frames || o.buffer > 0 && (!o.pace || o.buffer < 2) {
		return errors.New("buffer requires --pace and 2..16 frames within the show")
	}
	for _, src := range s.Sources {
		if src.LiveRows && !o.rows {
			return errors.New("LiveRows requires --rows")
		}
		if src.Live != "" && o.buffer != 0 {
			return errors.New("playout buffer requires file inputs")
		}
	}
	var rows rowMode
	if o.rows {
		rows, err = makeRows(s.Width, s.Height)
		if err != nil {
			return err
		}
		if o.reuse != 0 {
			return errors.New("row transport does not use a raw render cache")
		}
		size := rows.Capacity() + 4*(48000/s.FPS)
		if (size+2048)*len(s.Sources)+4096 > 128<<20 || ((size+3)&^3)*len(s.Sources)*s.Ring > 512<<20 {
			return errors.New("packed media budget exceeded")
		}
	}
	if err = os.Mkdir(o.out, 0700); err != nil {
		return err
	}
	path := func(name string) string { return filepath.Join(o.out, name) }
	var recording *os.File
	if o.restoreInputs != "" {
		recording, err = os.Open(o.restoreInputs)
		if err != nil {
			return err
		}
		defer recording.Close()
		if info, e := recording.Stat(); e != nil || !info.Mode().IsRegular() || info.Size() == 0 {
			return errors.New("expected a non-empty retained input file")
		}
	}
	feeds := make([]feed, len(s.Sources))
	for j, src := range s.Sources {
		// Recorded input is the sole source. Never reopen the original
		// media or contact the former producers during reconstruction.
		if recording != nil {
			break
		}
		if src.Live != "" {
			if !o.pace {
				return errors.New("live sources require --pace")
			}
			inlet, e := connectInlet(src.Live, 4*(s.Width*s.Height+48000/s.FPS), s.FPS, s.Frames, rows, src.LiveRows)
			if e != nil {
				return e
			}
			defer inlet.shutdown()
			feeds[j].inlet = inlet
			continue
		}
		for _, file := range []struct {
			name string
			into **os.File
		}{{src.Video, &feeds[j].video}, {src.Audio, &feeds[j].audio}} {
			name := file.name
			if !filepath.IsAbs(name) {
				name = filepath.Join(filepath.Dir(o.show), name)
			}
			f, e := os.Open(name)
			if e != nil {
				return e
			}
			defer f.Close()
			*file.into = f
		}
	}
	catalogPath, err := filepath.Abs(path("clips.bgra"))
	if err != nil {
		return err
	}
	cached, err := prepareClips(catalogPath, &s, feeds, o.preload<<20, rows)
	if err != nil {
		return err
	}
	var retained *os.File
	if o.retain {
		retained, err = os.OpenFile(path("inputs.pcf"), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if err != nil {
			return err
		}
		defer func() {
			if e := retained.Close(); err == nil {
				err = e
			}
		}()
	}
	var outputs []*os.File
	files := []string{"frames.ndjson"}
	if !o.discard {
		files = append(files, "program.bgra", "audio.s16le")
		if s.Multiview {
			files = append(files, "multiview.bgra")
		}
	}
	for _, name := range files {
		f, e := os.OpenFile(path(name), os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
		if e != nil {
			return e
		}
		outputs = append(outputs, f)
		defer func() {
			if e := f.Close(); err == nil {
				err = e
			}
		}()
	}
	var pipes []io.WriteCloser
	if o.pipes != "" {
		if runtime.GOOS != "windows" || !o.pace {
			return errors.New("engine pipes require Windows and --pace")
		}
		for _, id := range strings.Split(o.pipes, ",") {
			if !validName.MatchString(id) || len(id) < 16 || len(pipes) >= 2 {
				return errors.New("invalid studio pipe")
			}
			p, e := openEngine(id)
			if e != nil {
				return errors.New("engine pipe unavailable")
			}
			defer p.Close()
			pipes = append(pipes, p)
		}
	}
	cmd := exec.Command(tool("cell"), "--journal", path("studio.journal"))
	if o.twin {
		cmd = exec.Command(tool("twin"), "--worker", tool("cell"), "--work-dir", path("workers"), "--switch-at", strconv.Itoa(o.switchAt), "--replay-mib", strconv.Itoa(o.replay), "--checkpoint-window", strconv.Itoa(s.Ring+1+o.lead), "--witness", strconv.Itoa(o.lead+1))
	}
	if o.hotFailover {
		cmd.Args = append(cmd.Args, "--hot-failover")
	}
	if o.restore != "" {
		cmd.Args = append(cmd.Args, "--restore", o.restore)
	}
	view := 0
	if s.Multiview {
		view = 1
	}
	pixels, sound := s.Width*s.Height*4, 48000/s.FPS*4
	stride := 4096 + (sound+2048)*len(feeds)
	streamed := false
	for _, f := range feeds {
		if o.rows {
			stride += rows.Capacity()
		}
		if f.clip == nil {
			if !o.rows {
				stride += pixels
			}
			streamed = true
		}
	}
	expected := (pixels+rows.Overhead())*(1+view) + sound
	depth := s.Ring + 2 + o.lead
	if o.lead > 0 && (o.lead+1)*(expected+12288) > 256<<20 {
		return errors.New("commit queue exceeds 256 MiB")
	}
	if o.lead == 0 && streamed && pixels >= 1<<20 && (depth+1)*stride+2*expected <= 1<<30 {
		depth++
		for _, f := range feeds {
			if f.inlet != nil {
				depth--
				break
			}
		}
	}
	if o.rows && o.pace {
		defer prepareProcess(cmd)()
	}
	if o.rows && o.twin {
		cmd.Args = append(cmd.Args, "--prime")
	}
	shared, err := transport(cmd, stride, depth, expected, o.lead, s.Frames, o.portable)
	if err != nil {
		return err
	}
	if shared != nil {
		defer shared.close()
	}
	if cached && !o.rows {
		cmd.Env = append(cmd.Environ(), "PULSAR_STUDIO_CLIPS="+catalogPath, "PULSAR_STUDIO_REUSE_MIB="+strconv.Itoa(o.reuse))
	}
	cmd.Stderr = os.Stderr
	stdin, err := cmd.StdinPipe()
	if err != nil {
		return err
	}
	stdout, err := cmd.StdoutPipe()
	if err != nil {
		return err
	}
	if err = cmd.Start(); err != nil {
		return err
	}
	defer func() {
		stdin.Close()
		stdout.Close()
		if cmd.ProcessState == nil {
			cmd.Wait()
		}
	}()
	if o.rows {
		probe := []byte("\x06\x00\x00\x00PRIME5")
		if !o.twin {
			if _, err = stdin.Write(probe); err != nil {
				return err
			}
		}
		reply := make([]byte, len(probe))
		if _, err = io.ReadFull(stdout, reply); err != nil || !bytes.Equal(reply, probe) {
			return errors.New("mix preparation failed")
		}
	}
	var control chan Cue
	faults := make(chan error, 1)
	if o.control {
		control = make(chan Cue, 64)
		go readControl(os.Stdin, len(feeds), s.Frames, control, faults)
	}
	format := fmt.Sprintf("%d %d %d %d %d %d %d", s.Width, s.Height, s.FPS, len(feeds), s.Ring, s.AgeMS, view)
	queue := inputQueue{rows: rows, recording: recording, show: &s, feeds: feeds, arena: shared}
	defer queue.pending.Wait()
	if shared == nil {
		queue.scratch = make([]byte, stride)
	}
	var scratch []byte
	var prefix [24]byte
	copy(prefix[:], "PSV5")
	for i, v := range []int{s.Width, s.Height, s.FPS} {
		binary.LittleEndian.PutUint32(prefix[4+i*4:], uint32(v))
	}
	if o.rows {
		copy(prefix[:], "PSR5")
	}
	stage := outputStage{receipts: outputs[0], rows: rows, view: s.Multiview, buffered: o.buffer > 0, files: outputs, prefix: prefix, pixels: pixels, sound: sound, fps: s.FPS}
	var trace *receiptWriter
	if o.lead > 0 {
		trace = newReceiptWriter(outputs[0])
		stage.receipts = trace
		defer trace.finish()
	}
	var verified *programStore
	if shared != nil && cached && !streamed && o.discard && o.reuse > 0 {
		verified = newProgramStore(o.reuse<<20, pixels+sound)
	}
	if len(pipes) > 0 {
		stage.lanes = newLanes(pipes)
		stage.lanes.immutable = verified != nil
		defer stage.lanes.close()
	}
	// A stored Program has immutable ownership. Its verification
	// workspace belongs to the reader and never enters the playout FIFO.
	workSize, queueSize := expected, expected
	if verified != nil {
		verified.work = make([]byte, expected)
		workSize, queueSize = 0, pixels+sound
	}
	var pl *playout
	var pending []publication
	if o.lead > 0 {
		pending = make([]publication, o.lead+1)
		for i := range pending {
			pending[i].scratch = make([]byte, workSize+12288)
		}
	} else if o.buffer > 0 {
		if o.buffer*(queueSize+12288) > 256<<20 {
			return errors.New("playout buffer exceeds 256 MiB")
		}
		pl = newPlayout(o.buffer, workSize+12288, &stage)
		defer pl.stop()
	} else {
		scratch = make([]byte, workSize+12288)
	}
	var next *Cue
	cues := s.Cues
	route := []byte("-\n")
	deadline := time.Now().Add(3 * time.Second)
	for _, f := range feeds {
		if f.inlet != nil {
			if err = f.inlet.prime(deadline); err != nil {
				return err
			}
		}
	}
	if o.rows && o.pace {
		if pl == nil {
			defer playback.Lock()()
		}
		// Bound startup lead even if a gateway has stopped after tick zero.
		// Never wait on this barrier after the playout clock has started.
		waitUntil := time.Now().Add(frameTime(min(8, s.Frames), s.FPS))
		for _, f := range feeds {
			if f.inlet != nil {
				select {
				case <-f.inlet.filled:
				case <-time.After(time.Until(waitUntil)):
				}
			}
		}
	}
	missing, cursors := 0, 0
	preparationMisses := 0
	var maxPreparation time.Duration
	start := time.Now()
	for i := 0; i < s.Frames; i++ {
		due := time.Time{}
		if o.lead > 0 {
			scratch = pending[i%len(pending)].scratch
		}
		if pl != nil {
			scratch, err = pl.borrow()
			if err != nil {
				return err
			}
		} else if o.pace {
			due = start.Add(frameTime(i, s.FPS))
			time.Sleep(time.Until(due))
		}
		before := time.Now()
		if next == nil && control != nil {
			select {
			case c, ok := <-control:
				if ok {
					next = &c
				} else {
					control = nil
				}
			default:
			}
		}
		select {
		case e := <-faults:
			return e
		default:
		}
		if next != nil {
			if next.At < i {
				return errors.New("late live cue")
			}
			if next.At == i {
				route = appendCue(route[:0], *next)
				next = nil
			}
		}
		if len(cues) > 0 && cues[0].At == i {
			route = appendCue(route[:0], cues[0])
			cues = cues[1:]
		}
		p, offset, err := queue.frame(i, format, route)
		if err != nil {
			return err
		}
		if retained != nil {
			if _, err = retained.Write(p); err != nil {
				return err
			}
		}
		if shared != nil {
			p = fmt.Appendf(make([]byte, 4, 36), "PSM5 %d %d", i, offset)
			binary.LittleEndian.PutUint32(p, uint32(len(p)-4))
		}
		if _, err = stdin.Write(p); err != nil {
			return err
		}
		sent := time.Now()
		queue.prefetch(i + 1)
		var received time.Time
		receipt, b, e := response(stdout, i, format, expected, scratch, shared, verified, o.rows, &received)
		if e != nil {
			return fmt.Errorf("frame %d: %w", i, e)
		}
		if !s.available(i, receipt) {
			missing++
		} else if !s.aligned(i, receipt) {
			cursors++
		}
		item := publication{i, scratch, receipt, b, before, sent, received, time.Now(), due}
		if o.lead > 0 {
			// PGQ5 confirms i-lead. Tail frames require separate drain tickets.
			preparation := item.verified.Sub(due)
			maxPreparation = max(maxPreparation, preparation)
			if preparation > time.Second/time.Duration(s.FPS) {
				preparationMisses++
			}
			pending[i%len(pending)] = item
			if i >= o.lead {
				if err = stage.emit(pending[(i-o.lead)%len(pending)], due); err != nil {
					return err
				}
			}
		} else if pl != nil {
			pl.submit(item)
		} else if err = stage.emit(item, due); err != nil {
			return err
		}
	}
	for i := s.Frames - o.lead; i < s.Frames; i++ {
		// Tail releases are individually durable. Do not join the
		// final group early and stall the preceding playout deadline.
		ticket := fmt.Appendf(make([]byte, 4, 36), "PGD5 %d", i)
		binary.LittleEndian.PutUint32(ticket, uint32(len(ticket)-4))
		if _, err = stdin.Write(ticket); err != nil {
			return err
		}
		ack := make([]byte, len(ticket))
		if _, err = io.ReadFull(stdout, ack); err != nil || !bytes.Equal(ack, ticket) {
			return errors.New("unconfirmed journal tail")
		}
		due := start.Add(frameTime(i+o.lead, s.FPS))
		if err = stage.emit(pending[i%len(pending)], due); err != nil {
			return err
		}
	}
	if pl != nil {
		if err = pl.drain(); err != nil {
			return err
		}
	}
	// Signal EOF on each engine immediately after its own final write.
	// Waiting for Twin teardown and disk sync first would hold an empty
	// renderer FIFO open for arbitrary extra video ticks.
	if stage.lanes != nil {
		stage.lanes.close()
	}
	if err = stdin.Close(); err != nil {
		return err
	}
	if n, e := stdout.Read(scratch[:1]); n != 0 || e != io.EOF {
		return errors.New("unexpected trailing data")
	}
	if err = cmd.Wait(); err != nil {
		return err
	}
	var maxTraceWrite time.Duration
	if trace != nil {
		if err = trace.finish(); err != nil {
			return err
		}
		maxTraceWrite = trace.slowest
	}
	if retained != nil {
		if err = retained.Sync(); err != nil {
			return err
		}
	}
	for _, f := range outputs {
		if err = f.Sync(); err != nil {
			return err
		}
	}
	hits := 0
	if verified != nil {
		hits = verified.hits
	}
	if err = json.NewEncoder(os.Stdout).Encode(map[string]any{
		"max_async_receipt_write_ns": maxTraceWrite.Nanoseconds(),
		"restoring":                  o.restore != "", "recorded_inputs": recording != nil,
		"commit_lead": o.lead, "preparation_misses": preparationMisses, "max_preparation_ns": maxPreparation.Nanoseconds(),
		"verified_reuse": hits, "frames": s.Frames, "elapsed_ns": time.Since(start).Nanoseconds(),
		"over_budget": stage.late, "max_ns": stage.slowest.Nanoseconds(), "buffer_frames": o.buffer,
		"underruns": stage.underrun, "missed_playout": stage.missed, "max_delivery_ns": stage.maxDelay.Nanoseconds(),
		"unexpected_missing": missing, "cursor_errors": cursors, "strict_60": o.strict, "rows": o.rows,
	}); err != nil {
		return err
	}
	if o.strict {
		if preparationMisses != 0 {
			return fmt.Errorf("1080p60 failed: %d late preparations", preparationMisses)
		}
		return stage.qualify(missing, cursors)
	}
	return nil
}
func main() {
	var o options
	flag.StringVar(&o.show, "show", "", "show manifest")
	flag.StringVar(&o.out, "out", "", "fresh output directory")
	flag.StringVar(&o.restore, "restore", "", "closed journal, omit cues and control. With twin use a commit lead")
	flag.StringVar(&o.restoreInputs, "restore-inputs", "", "reconstruct from the retained PCF5R file without opening the original sources")
	flag.StringVar(&o.pipes, "pipes", "", "one or two comma-separated Pulsar pipe identifiers")
	flag.BoolVar(&o.hotFailover, "hot-failover", false, "let the surviving twin continue without waiting for a replacement")
	flag.BoolVar(&o.twin, "twin", false, "mirror the program")
	flag.BoolVar(&o.pace, "pace", false, "pace to show rate")
	flag.BoolVar(&o.discard, "discard", false, "skip raw files")
	flag.BoolVar(&o.control, "control", false, "accept ordered future cue JSON lines on stdin")
	flag.IntVar(&o.reuse, "reuse-mib", 0, "per-cell immutable clip render cache in MiB")
	flag.IntVar(&o.preload, "preload-mib", 0, "snapshot complete looping clips within 1..256 MiB")
	flag.IntVar(&o.lead, "commit-lead", 0, "Windows mapped twin: pipeline 1..10 frames, only publish confirmed journal entries")
	flag.IntVar(&o.buffer, "buffer", 0, "prebuffer 2..16 verified file frames for paced playout")
	flag.IntVar(&o.switchAt, "switch-at", -1, "planned mirror promotion at frame")
	flag.IntVar(&o.replay, "replay-mib", 256, "mirror replay budget")
	flag.BoolVar(&o.portable, "portable", false, "transfer all media via worker pipes")
	flag.BoolVar(&o.strict, "strict-60", false, "require 1080p60 and fail after drain on missed deadlines or source gaps")
	flag.BoolVar(&o.rows, "rows", false, "use lossless independent scanline packets and mixer")
	flag.BoolVar(&o.retain, "retain", false, "keep complete input packets for reconstruction")
	flag.Parse()
	if flag.NArg() != 0 {
		flag.Usage()
		os.Exit(2)
	}
	if err := run(o); err != nil {
		fmt.Fprintln(os.Stderr, "studio:", err)
		os.Exit(1)
	}
}
