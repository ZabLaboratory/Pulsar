package main

import (
	"encoding/binary"
	"errors"
	"io"
	"os/exec"
	"strconv"
	"time"
)

const maxPayload = 128 << 20

// Keep the prefix to forward the packet in one write. EOF is clean only
// before the first byte of a new header.
func readPacket(src io.Reader, reuse []byte) ([]byte, error) {
	var header [4]byte
	if _, err := io.ReadFull(src, header[:]); err != nil {
		return nil, err
	}
	size := binary.LittleEndian.Uint32(header[:])
	if size > maxPayload {
		return nil, errors.New("packet too large")
	}
	n := int(size) + 4
	if cap(reuse) < n {
		reuse = make([]byte, n)
	}
	p := reuse[:n]
	copy(p, header[:])
	_, err := io.ReadFull(src, p[4:])
	if err == io.EOF {
		err = io.ErrUnexpectedEOF
	}
	return p, err
}

func send(dst io.Writer, p []byte) error {
	n, err := dst.Write(p)
	if err == nil && n != len(p) {
		return io.ErrShortWrite
	}
	return err
}

type worker struct {
	cmd      *exec.Cmd
	in       io.WriteCloser
	out      io.ReadCloser
	response []byte
}

func start(exe, journal string, resumeAt int64, restorePath string) (*worker, error) {
	args := []string{"--journal", journal}
	if restorePath != "" {
		if resumeAt != 0 {
			return nil, errors.New("journal reconstruction requires frame zero")
		}
		args = append(args, "--restore", restorePath)
	} else if resumeAt > 0 {
		args = append(args, "--resume-at", strconv.FormatInt(resumeAt, 10))
	}
	cmd := exec.Command(exe, args...)
	// Child stderr is discarded. Only the supervisor emits diagnostics.
	in, err := cmd.StdinPipe()
	if err != nil {
		return nil, err
	}
	out, err := cmd.StdoutPipe()
	if err != nil {
		in.Close()
		return nil, err
	}
	if err = cmd.Start(); err != nil {
		in.Close()
		out.Close()
		return nil, err
	}
	return &worker{cmd: cmd, in: in, out: out}, nil
}

// A deadline must also interrupt a blocked write when a worker stops
// consuming stdin. Kill the direct child and join its I/O before Wait.
func (w *worker) exchange(request []byte, deadline time.Time) string {
	if !time.Now().Before(deadline) {
		return "timeout"
	}
	timer := time.AfterFunc(time.Until(deadline), func() { w.cmd.Process.Kill() })
	err := send(w.in, request)
	if err == nil {
		w.response, err = readPacket(w.out, w.response)
	}
	if !timer.Stop() || !time.Now().Before(deadline) {
		return "timeout"
	}
	if err != nil {
		return "transport"
	}
	return ""
}

func (w *worker) abort() {
	w.cmd.Process.Kill()
	w.cmd.Wait()
}

// Close the request stream, verify there is no unsolicited output and
// give the engine time to flush its private journal.
func (w *worker) finish(timeout time.Duration) string {
	timer := time.AfterFunc(timeout, func() { w.cmd.Process.Kill() })
	w.in.Close()
	var extra [1]byte
	n, err := w.out.Read(extra[:])
	if n != 0 || err != io.EOF {
		w.cmd.Process.Kill()
	}
	exit := w.cmd.Wait()
	if !timer.Stop() {
		return "timeout"
	}
	if n != 0 {
		return "extra_output"
	}
	if err != io.EOF || exit != nil {
		return "shutdown"
	}
	return ""
}
