//go:build !windows

package main

import "github.com/ebitengine/purego"

func openNDI(path string) (uintptr, func(), error) {
	h, e := purego.Dlopen(path, purego.RTLD_NOW|purego.RTLD_LOCAL)
	return h, func() { purego.Dlclose(h) }, e
}
