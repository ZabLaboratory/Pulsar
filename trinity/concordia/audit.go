package main

import (
	"database/sql"
	"errors"
	"math"
)

type trackAudit struct {
	Samples     int64 `json:"samples"`
	First       int64 `json:"first_sequence"`
	Last        int64 `json:"last_sequence"`
	Missing     int64 `json:"derived_missing"`
	Explained   int64 `json:"recorded_explained"`
	Unexplained int64 `json:"unexplained_holes"`
	Duplicates  int64 `json:"duplicate_sequences"`
}
type interval struct{ lo, hi int64 }

// Only exact, positioned claims are admissible. Legacy aggregate drop counts
// have no position and must never explain another hole. Merge overlaps once.
func claims(gaps []gap) []interval {
	var out []interval
	for _, g := range gaps {
		if g.Count <= 0 || g.After < -1 || g.After >= math.MaxInt64-g.Count {
			continue
		}
		switch g.Reason {
		case "eviction", "sequence_skip", "packet_loss":
		default:
			continue
		}
		x := interval{g.After + 1, g.After + g.Count + 1}
		if n := len(out); n > 0 && out[n-1].hi >= x.lo {
			out[n-1].hi = max(out[n-1].hi, x.hi)
		} else {
			out = append(out, x)
		}
	}
	return out
}
func (a *trackAudit) hole(lo, hi int64, c []interval) []interval {
	if hi <= lo {
		return c
	}
	a.Missing += hi - lo
	for len(c) > 0 && c[0].lo < hi {
		a.Explained += max(int64(0), min(hi, c[0].hi)-max(lo, c[0].lo))
		if c[0].hi > hi {
			break
		}
		c = c[1:]
	}
	a.Unexplained = a.Missing - a.Explained
	return c
}

type trackKey struct {
	epoch int
	track string
}

func (s *store) inspect(name string, detail bool) (object, error) {
	tx, e := s.Begin()
	if e != nil {
		return nil, e
	}
	defer tx.Rollback()
	r, e := scanSource(tx.QueryRow(sourceQuery+" WHERE logical_name=?", name))
	if e != nil {
		return nil, e
	}
	rows, e := tx.Query("SELECT epoch,reason,format_hash,started_wall_us FROM epochs WHERE source_id=? ORDER BY epoch", r.ID)
	if e != nil {
		return nil, e
	}
	history := []object{}
	for rows.Next() {
		var ep int
		var reason, hash string
		var when int64
		if e = rows.Scan(&ep, &reason, &hash, &when); e != nil {
			return nil, e
		}
		history = append(history, object{"epoch": ep, "reason": reason, "format_hash": hash, "started_wall_us": when})
	}
	if e = rows.Err(); e != nil {
		return nil, e
	}
	rows, e = tx.Query("SELECT epoch,essence,after_sequence,missing_count,media_time_us,reason FROM gaps WHERE source_id=? ORDER BY epoch,essence,after_sequence,id", r.ID)
	if e != nil {
		return nil, e
	}
	gaps := []gap{}
	byTrack := map[trackKey][]gap{}
	var unknown, loss int64
	for rows.Next() {
		g := gap{ID: r.ID}
		if e = rows.Scan(&g.Epoch, &g.Track, &g.After, &g.Count, &g.Media, &g.Reason); e != nil {
			return nil, e
		}
		k := trackKey{g.Epoch, g.Track}
		byTrack[k] = append(byTrack[k], g)
		gaps = append(gaps, g)
		if g.Count < 0 {
			unknown++
		} else if g.Reason != "eviction" {
			loss += g.Count
		}
	}
	if e = rows.Err(); e != nil {
		return nil, e
	}
	rows, e = tx.Query(`SELECT epoch,essence,max(last_sequence) FROM (
 SELECT epoch,essence,last_sequence FROM watermarks WHERE source_id=?
 UNION ALL SELECT epoch,essence,max(sequence) FROM samples WHERE source_id=? GROUP BY epoch,essence)
 GROUP BY epoch,essence`, r.ID, r.ID)
	if e != nil {
		return nil, e
	}
	tracks := map[trackKey]int64{}
	for rows.Next() {
		var k trackKey
		var high int64
		if e = rows.Scan(&k.epoch, &k.track, &high); e != nil {
			return nil, e
		}
		tracks[k] = high
	}
	if e = rows.Err(); e != nil {
		return nil, e
	}
	epochs := map[int]map[string]trackAudit{}
	counts := map[string]int64{}
	var failures, holes, duplicates int64
	for k, high := range tracks {
		if high < 0 || high == math.MaxInt64 {
			return nil, errors.New("invalid sequence watermark")
		}
		a, failed, e := auditTrack(tx, r.ID, k, high, claims(byTrack[k]))
		if e != nil {
			return nil, e
		}
		if epochs[k.epoch] == nil {
			epochs[k.epoch] = map[string]trackAudit{}
		}
		epochs[k.epoch][k.track] = a
		counts[k.track] += a.Samples
		failures += failed
		holes += a.Unexplained
		duplicates += a.Duplicates
	}
	audit := object{"source_id": r.ID, "logical_name": name, "epoch": r.Epoch, "epochs": epochs, "hash_failures": failures, "gaps_recorded": len(gaps), "unexplained_holes": holes, "duplicate_sequences": duplicates, "reported_losses": loss, "unknown_discontinuities": unknown, "integrity_ok": failures == 0 && holes == 0 && duplicates == 0}
	if !detail {
		return audit, nil
	}
	return object{"source": r, "epochs": history, "samples_total": counts["video"] + counts["audio"], "samples_video": counts["video"], "samples_audio": counts["audio"], "gaps": gaps, "audit": audit}, nil
}

func auditTrack(tx *sql.Tx, id string, k trackKey, high int64, c []interval) (trackAudit, int64, error) {
	a := trackAudit{First: -1, Last: -1}
	rows, e := tx.Query("SELECT sequence,payload,payload_sha256 FROM samples WHERE source_id=? AND epoch=? AND essence=? ORDER BY sequence", id, k.epoch, k.track)
	if e != nil {
		return a, 0, e
	}
	defer rows.Close()
	var failures int64
	for rows.Next() {
		var seq int64
		var data []byte
		var hash string
		if e = rows.Scan(&seq, &data, &hash); e != nil {
			return a, 0, e
		}
		if seq < 0 {
			return a, 0, errors.New("negative sequence")
		}
		if digest(data) != hash {
			failures++
		}
		if a.Samples == 0 {
			a.First = seq
		}
		if seq == a.Last {
			a.Duplicates++
		}
		c = a.hole(a.Last+1, seq, c)
		a.Last = seq
		a.Samples++
	}
	a.hole(a.Last+1, high+1, c)
	return a, failures, rows.Err()
}
