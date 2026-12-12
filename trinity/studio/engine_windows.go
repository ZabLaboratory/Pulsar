package main

import (
	"fmt"
	"golang.org/x/sys/windows"
	"io"
	"runtime"
	"time"
)

// A suspended renderer must not hold its peer indefinitely. Use overlapped
// writes, cancel overdue work and join it before returning the frame buffer.
type enginePipe struct {
	handle, event windows.Handle
	deadline      time.Time
}

func (p *enginePipe) setFrameDeadline(d time.Time) { p.deadline = d }

func openEngine(id string) (io.WriteCloser, error) {
	name, err := windows.UTF16PtrFromString("\\\\.\\pipe\\pulsar-studio-" + id)
	if err != nil {
		return nil, err
	}
	h, err := windows.CreateFile(name, windows.GENERIC_WRITE, 0, nil, windows.OPEN_EXISTING,
		windows.FILE_FLAG_OVERLAPPED|windows.SECURITY_SQOS_PRESENT|windows.SECURITY_IDENTIFICATION, 0)
	if err != nil {
		return nil, err
	}
	event, err := windows.CreateEvent(nil, 1, 0, nil)
	if err != nil {
		windows.CloseHandle(h)
		return nil, err
	}
	return &enginePipe{handle: h, event: event}, nil
}

func (p *enginePipe) Close() error {
	if p.handle == 0 {
		return nil
	}
	windows.CloseHandle(p.event)
	err := windows.CloseHandle(p.handle)
	p.handle = 0
	return err
}
func (p *enginePipe) Write(data []byte) (int, error) {
	defer runtime.KeepAlive(data)
	if time.Until(p.deadline) <= 0 {
		return 0, fmt.Errorf("renderer frame expired")
	}
	if err := windows.ResetEvent(p.event); err != nil {
		return 0, err
	}
	op := windows.Overlapped{HEvent: p.event}
	var done uint32
	err := windows.WriteFile(p.handle, data, &done, &op)
	if err == windows.ERROR_IO_PENDING {
		remain := max(time.Until(p.deadline), 0)
		ms := uint32((remain + time.Millisecond - 1) / time.Millisecond)
		which, e := windows.WaitForSingleObject(p.event, ms)
		if e != nil || which != windows.WAIT_OBJECT_0 {
			windows.CancelIoEx(p.handle, &op)
			windows.GetOverlappedResult(p.handle, &op, &done, true)
			return int(done), fmt.Errorf("renderer write timeout")
		}
		err = windows.GetOverlappedResult(p.handle, &op, &done, false)
	}
	if int(done) != len(data) && err == nil {
		err = io.ErrShortWrite
	}
	return int(done), err
}
