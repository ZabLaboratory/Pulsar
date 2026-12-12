// pulsar-twin supervises two deterministic, private stdio engines.
package main

import (
	"encoding/json"
	"errors"
	"flag"
	"io"
	"os"
	"path/filepath"
	"time"
)

type config struct {
	worker, dir, restorePath string
	prime                    bool
	hot                      bool
	timeout                  time.Duration
	switchAt                 int64
	replayBytes              int64
	window                   int
	witness                  int
}

func parse(args []string) (config, error) {
	var c config
	flags := flag.NewFlagSet("pulsar-twin", flag.ContinueOnError)
	flags.SetOutput(io.Discard)
	flags.BoolVar(&c.prime, "prime", false, "require both cells ready before reading the first tick")
	flags.BoolVar(&c.hot, "hot-failover", false, "continue on the survivor during private replay or permanently for shared tickets")
	flags.StringVar(&c.worker, "worker", "", "engine executable")
	flags.StringVar(&c.restorePath, "restore", "", "closed cell journal for reconstruction from frame zero")
	flags.StringVar(&c.dir, "work-dir", "", "new journal directory")
	ms := flags.Int64("timeout-ms", 3000, "deadline for each pair of responses, full replay or shutdown")
	flags.Int64Var(&c.switchAt, "switch-at", -1, "zero-based planned change, -1 disables")
	mb := flags.Int64("replay-mib", 256, "maximum cached request and response bytes in MiB")
	flags.IntVar(&c.witness, "witness", 1, "recent checkpoint replies to verify before rejoining")
	flags.IntVar(&c.window, "checkpoint-window", 0, "pulsar-cell only, retain the last N complete frame pairs")
	if err := flags.Parse(args); err != nil || flags.NArg() != 0 || c.worker == "" || c.dir == "" ||
		*ms < 1 || *ms > 600000 || c.switchAt < -1 || *mb < 0 || *mb > 4096 ||
		c.window < 0 || c.window > maxFrames || c.witness < 1 || c.witness > max(1, c.window) {
		return c, errors.New("usage: pulsar-twin --worker FILE --work-dir NEW_DIR [--prime] [--hot-failover] [--restore FILE] [--timeout-ms 1..600000] [--switch-at INDEX] [--replay-mib 0..4096] [--checkpoint-window 0..65536] [--witness N]")
	}
	c.timeout = time.Duration(*ms) * time.Millisecond
	c.replayBytes = *mb << 20
	var err error
	c.dir, err = filepath.Abs(c.dir)
	if err != nil {
		return c, errors.New("invalid work directory")
	}
	c.worker, err = filepath.Abs(c.worker)
	if err != nil {
		return c, errors.New("invalid worker path")
	}
	if c.restorePath != "" {
		c.restorePath, err = filepath.Abs(c.restorePath)
		if err != nil {
			return c, errors.New("invalid restore path")
		}
		st, err := os.Stat(c.restorePath)
		if err != nil || !st.Mode().IsRegular() || st.Size() == 0 {
			return c, errors.New("expected a non-empty closed journal")
		}
	}
	return c, nil
}

type event map[string]any

func run(args []string, input io.Reader, output, diag io.Writer) int {
	log := json.NewEncoder(diag)
	c, err := parse(args)
	if err != nil {
		log.Encode(event{"event": "error", "reason": err.Error()})
		return 2
	}
	if err = os.Mkdir(c.dir, 0700); err != nil {
		log.Encode(event{"event": "error", "reason": "work directory must be new with an existing parent"})
		return 2
	}
	s := supervisor{config: c, log: log}
	if err = s.serve(input, output); err != nil {
		log.Encode(event{"event": "error", "reason": err.Error(), "published": s.frame})
		return 1
	}
	log.Encode(event{"event": "complete", "published": s.frame, "slot": s.primary})
	return 0
}

func main() { os.Exit(run(os.Args[1:], os.Stdin, os.Stdout, os.Stderr)) }
