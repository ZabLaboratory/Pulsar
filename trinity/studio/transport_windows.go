// The controller is the sole writer of the input ring. It may start the
// next tick as soon as the survivor replies, even while the other cell is
// warming up. Keep one slot beyond the complete recovery window,
// plus a further slot when preparing the next frame from regular files.
package main

import (
	"crypto/rand"
	"encoding/hex"
	"fmt"
	"os"
	"os/exec"
	"syscall"
	"unsafe"

	"github.com/ebitengine/purego"
	"golang.org/x/sys/windows"
)

// Keep the clock and the small supervisor ahead of bulk TCP ingress.
func prepareProcess(cmd *exec.Cmd) func() {
	cmd.SysProcAttr = &syscall.SysProcAttr{CreationFlags: windows.ABOVE_NORMAL_PRIORITY_CLASS}
	self := windows.CurrentProcess()
	prior, err := windows.GetPriorityClass(self)
	if err != nil || (prior != windows.NORMAL_PRIORITY_CLASS && prior != windows.BELOW_NORMAL_PRIORITY_CLASS) || windows.SetPriorityClass(self, windows.ABOVE_NORMAL_PRIORITY_CLASS) != nil {
		return func() {}
	}
	return func() { _ = windows.SetPriorityClass(self, prior) }
}

func transport(cmd *exec.Cmd, stride, count, size, lead, frames int, portable bool) (*arena, error) {
	if portable {
		return nil, nil
	}
	var token [16]byte
	if _, err := rand.Read(token[:]); err != nil {
		return nil, err
	}
	name := hex.EncodeToString(token[:])
	id, err := windows.UTF16PtrFromString("Local\\Pulsar5-" + name)
	if err != nil {
		return nil, err
	}
	total := stride*count + size*2
	if total > 1<<30 {
		return nil, fmt.Errorf("shared memory exceeds 1 GiB")
	}
	h, err := windows.CreateFileMapping(windows.InvalidHandle, nil, windows.PAGE_READWRITE, 0, uint32(total), id)
	if err != nil {
		if h != 0 {
			windows.CloseHandle(h)
		}
		return nil, err
	}
	// Keep the Win32 LPVOID return pointer typed through the ABI boundary.
	var mapView func(windows.Handle, uint32, uint32, uint32, uintptr) *byte
	purego.RegisterFunc(&mapView, windows.NewLazySystemDLL("kernel32.dll").NewProc("MapViewOfFile").Addr())
	address := mapView(h, windows.FILE_MAP_WRITE|windows.FILE_MAP_READ, 0, 0, uintptr(total))
	if address == nil {
		windows.CloseHandle(h)
		return nil, fmt.Errorf("cannot map media arena")
	}
	data := unsafe.Slice(address, total)
	descriptor := fmt.Sprintf("PULSAR_STUDIO_IO=%s %d %d %d", name, stride, count, size)
	if lead > 0 {
		descriptor += fmt.Sprintf(" %d %d", lead, frames)
	}
	cmd.Env = append(os.Environ(), descriptor)
	return &arena{lead, data[:stride*count], stride, count, [][]byte{data[stride*count : total-size], data[total-size:]}, func() {
		windows.UnmapViewOfFile(uintptr(unsafe.Pointer(address)))
		windows.CloseHandle(h)
	}}, nil
}
