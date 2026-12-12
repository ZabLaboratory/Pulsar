package main

import (
	"context"
	"errors"
	"math"
	"net"
	"strings"
)

func hardwareCLI(parent context.Context, cmd string, c options, path string) (any, error) {
	if math.IsNaN(c.seconds) || c.seconds <= 0 || c.seconds > 86400 || c.domain < 0 || c.domain > 255 {
		return nil, errors.New("invalid duration or domain")
	}
	ctx, cancel := context.WithTimeout(parent, c.timeout())
	defer cancel()
	if strings.HasPrefix(cmd, "ndi-") {
		return ndiRun(ctx, cmd, c, path)
	}
	ip := net.ParseIP(c.bind)
	if ip == nil || ip.To4() == nil || !ip.IsLoopback() && !c.remote {
		return nil, errors.New("expected IPv4 literal, non-loopback requires --allow-remote")
	}
	if strings.HasPrefix(cmd, "ptp-") {
		return ptpRun(ctx, cmd, c)
	}
	return videoRun(ctx, cmd, c, path)
}
