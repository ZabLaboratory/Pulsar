//go:build !windows

package main

import (
	"errors"
	"io"
	"os/exec"
)

func openEngine(_ string) (io.WriteCloser, error) {
	return nil, errors.New("engine pipes require Windows")
}

func prepareProcess(_ *exec.Cmd) func() { return func() {} }

func transport(_ *exec.Cmd, _, _, _, _, _ int, _ bool) (*arena, error) { return nil, nil }
