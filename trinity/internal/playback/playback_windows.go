// Package playback scopes MMCSS to a single clock or exchange loop.
package playback

import (
	"runtime"
	"unsafe"

	"golang.org/x/sys/windows"
)

// Lock requests Playback scheduling for this goroutine. Defer the returned
// function on the same goroutine, including when registration is unavailable.
func Lock() func() {
	avrt := windows.NewLazySystemDLL("avrt.dll")
	join := avrt.NewProc("AvSetMmThreadCharacteristicsW")
	leave := avrt.NewProc("AvRevertMmThreadCharacteristics")
	if join.Find() != nil || leave.Find() != nil {
		return func() {}
	}
	task, _ := windows.UTF16PtrFromString("Playback")
	var index uint32
	runtime.LockOSThread()
	h, _, _ := join.Call(uintptr(unsafe.Pointer(task)), uintptr(unsafe.Pointer(&index)))
	if h == 0 {
		runtime.UnlockOSThread()
		return func() {}
	}
	return func() {
		// If Windows cannot restore the thread, let it exit together
		// with its dedicated goroutine instead of returning it to Go.
		if ok, _, _ := leave.Call(h); ok != 0 {
			runtime.UnlockOSThread()
		}
	}
}
