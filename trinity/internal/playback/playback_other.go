//go:build !windows

package playback

// Lock leaves scheduling to the OS outside Windows.
func Lock() func() { return func() {} }
