package main

import "golang.org/x/sys/windows"

func openNDI(path string) (uintptr, func(), error) {
	h, e := windows.LoadLibraryEx(path, 0, windows.LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|windows.LOAD_LIBRARY_SEARCH_SYSTEM32)
	return uintptr(h), func() { windows.FreeLibrary(h) }, e
}
