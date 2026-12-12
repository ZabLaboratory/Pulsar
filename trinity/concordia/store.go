package main

import (
	"crypto/sha256"
	"database/sql"
	_ "embed"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"regexp"
	"strings"
	"time"

	"github.com/google/uuid"
	_ "modernc.org/sqlite"
)

//go:embed schema.sql
var schema string

type object = map[string]any
type source struct {
	ID        string          `json:"source_id"`
	Name      string          `json:"logical_name"`
	Epoch     int             `json:"epoch"`
	Clock     string          `json:"clock_domain"`
	Hash      string          `json:"format_hash"`
	Format    json.RawMessage `json:"essence_set"`
	Transport string          `json:"transport"`
	Legs      json.RawMessage `json:"redundant_legs"`
	Admission string          `json:"admission_state"`
	Health    string          `json:"health"`
}
type sample struct {
	Row, PTS, Seq, Duration, Arrival int64
	DTS                              *int64
	Epoch                            int
	Track, Reason                    string
	Payload                          []byte
}

func (s sample) decodeTime() int64 {
	if s.DTS != nil {
		return *s.DTS
	}
	return s.PTS
}

type store struct {
	*sql.DB
	frames, bytes int64
}
type gap struct {
	Epoch  int    `json:"epoch"`
	After  int64  `json:"after_sequence"`
	Count  int64  `json:"missing_count"`
	Media  int64  `json:"media_time_us"`
	Reason string `json:"reason"`
	Track  string `json:"essence"`
	ID     string `json:"source_id"`
}

var nameRE = regexp.MustCompile("^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

func digest(b []byte) string { return fmt.Sprintf("%x", sha256.Sum256(b)) }
func nowUS() int64           { return time.Now().UnixMicro() }

func openStore(path string, frames, bytes int64) (*store, error) {
	if path == "" || strings.HasPrefix(path, "file:") || strings.Contains(path, "?") {
		return nil, errors.New("expected a local --db path")
	}
	if path != ":memory:" {
		f, e := os.OpenFile(path, os.O_CREATE|os.O_RDWR, 0600)
		if e != nil {
			return nil, e
		}
		if e = f.Close(); e != nil {
			return nil, e
		}
	}
	db, e := sql.Open("sqlite", path)
	if e != nil {
		return nil, e
	}
	db.SetMaxOpenConns(1)
	if _, e = db.Exec("PRAGMA busy_timeout=5000; PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL"); e == nil {
		e = migrate(db)
	}
	if e != nil {
		db.Close()
		return nil, e
	}
	return &store{db, frames, bytes}, nil
}

// Preserve the MVP video-only key by rebuilding it atomically with an essence column.
func migrate(db *sql.DB) error {
	tx, e := db.Begin()
	if e != nil {
		return e
	}
	defer tx.Rollback()
	var current bool
	if e = tx.QueryRow("SELECT EXISTS(SELECT 1 FROM sqlite_master WHERE type='table' AND name='watermarks')").Scan(&current); e != nil {
		return e
	}
	if current {
		return tx.Commit()
	}
	var old, missingDTS, oldGap bool
	e = tx.QueryRow(`SELECT
 (EXISTS(SELECT 1 FROM pragma_table_info('samples')) AND NOT EXISTS(SELECT 1 FROM pragma_table_info('samples') WHERE name='essence')),
 NOT EXISTS(SELECT 1 FROM pragma_table_info('samples') WHERE name='dts_us'),
 (EXISTS(SELECT 1 FROM pragma_table_info('gaps')) AND NOT EXISTS(SELECT 1 FROM pragma_table_info('gaps') WHERE name='essence'))`).Scan(&old, &missingDTS, &oldGap)
	if e != nil {
		return e
	}
	if oldGap {
		if _, e = tx.Exec("ALTER TABLE gaps ADD COLUMN essence TEXT NOT NULL DEFAULT 'video'"); e != nil {
			return e
		}
	}
	if old {
		if _, e = tx.Exec("DROP INDEX IF EXISTS idx_samples_seq; ALTER TABLE samples RENAME TO samples_mvp"); e != nil {
			return e
		}
	}
	if _, e = tx.Exec(schema); e != nil {
		return e
	}
	if old {
		_, e = tx.Exec(`INSERT INTO samples SELECT source_id,epoch,'video',media_time_us,sequence,duration_us,format_hash,discontinuity,payload,payload_sha256,arrival_wall_us,NULL FROM samples_mvp; DROP TABLE samples_mvp`)
	} else if missingDTS {
		var present int
		e = tx.QueryRow("SELECT count(*) FROM pragma_table_info('samples') WHERE name='dts_us'").Scan(&present)
		if e == nil && present == 0 {
			_, e = tx.Exec("ALTER TABLE samples ADD COLUMN dts_us INTEGER")
		}
	}
	if e != nil {
		return e
	}
	if _, e = tx.Exec(`INSERT OR IGNORE INTO watermarks SELECT source_id,epoch,essence,max(sequence) FROM samples GROUP BY source_id,epoch,essence`); e != nil {
		return e
	}
	return tx.Commit()
}

const sourceQuery = `SELECT source_id,logical_name,epoch,clock_domain,format_hash,essence_set,transport,redundant_legs,admission_state,health FROM sources`

func scanSource(row interface{ Scan(...any) error }) (source, error) {
	var r source
	var format, legs string
	e := row.Scan(&r.ID, &r.Name, &r.Epoch, &r.Clock, &r.Hash, &format, &r.Transport, &legs, &r.Admission, &r.Health)
	r.Format = json.RawMessage(format)
	r.Legs = json.RawMessage(legs)
	return r, e
}
func (s *store) sources() ([]source, error) {
	rows, e := s.Query(sourceQuery + " ORDER BY logical_name")
	if e != nil {
		return nil, e
	}
	defer rows.Close()
	list := []source{}
	for rows.Next() {
		r, e := scanSource(rows)
		if e != nil {
			return nil, e
		}
		list = append(list, r)
	}
	return list, rows.Err()
}
func (s *store) register(name, clock, transport string, format object) (source, error) {
	if !nameRE.MatchString(name) {
		return source{}, errors.New("invalid logical source name")
	}
	b, e := json.Marshal(format)
	if e != nil {
		return source{}, e
	}
	hash := digest(b)[:16]
	now := nowUS()
	tx, e := s.Begin()
	if e != nil {
		return source{}, e
	}
	defer tx.Rollback()
	result, e := tx.Exec(`INSERT INTO sources VALUES(?,?,?,?,?,?,?,'[]','admitted','unknown',NULL,?,NULL,?,?) ON CONFLICT(logical_name) DO NOTHING`, strings.ReplaceAll(uuid.NewString(), "-", ""), name, 0, clock, hash, string(b), transport, now, now, now)
	if e != nil {
		return source{}, e
	}
	r, e := scanSource(tx.QueryRow(sourceQuery+" WHERE logical_name=?", name))
	if e != nil {
		return r, e
	}
	n, _ := result.RowsAffected()
	reason := ""
	if n > 0 {
		reason = "initial"
	} else if r.Hash != hash {
		reason = "format_change"
		r.Epoch++
	} else {
		var used bool
		if e = tx.QueryRow("SELECT EXISTS(SELECT 1 FROM watermarks WHERE source_id=? AND epoch=?)", r.ID, r.Epoch).Scan(&used); e != nil {
			return r, e
		}
		if used {
			if e = addGap(tx, gap{r.Epoch, -1, -1, 0, "transport_loss", "video", r.ID}); e != nil {
				return r, e
			}
			reason = "resync"
			r.Epoch++
		}
	}
	if reason != "" {
		if _, e = tx.Exec("INSERT INTO epochs VALUES(?,?,?,?,?)", r.ID, r.Epoch, reason, hash, now); e != nil {
			return r, e
		}
	}
	_, e = tx.Exec(`UPDATE sources SET epoch=?,clock_domain=?,transport=?,format_hash=?,essence_set=?,admission_state='admitted',health='unknown',updated_wall_us=? WHERE source_id=?`, r.Epoch, clock, transport, hash, string(b), now, r.ID)
	if e != nil {
		return r, e
	}
	r.Clock, r.Transport, r.Hash, r.Format, r.Admission, r.Health = clock, transport, hash, b, "admitted", "unknown"
	return r, tx.Commit()
}

type executor interface {
	Exec(string, ...any) (sql.Result, error)
}

func addGap(db executor, g gap) error {
	_, e := db.Exec("INSERT INTO gaps(source_id,epoch,after_sequence,missing_count,media_time_us,reason,essence) VALUES(?,?,?,?,?,?,?)", g.ID, g.Epoch, g.After, g.Count, g.Media, g.Reason, g.Track)
	return e
}

var duplicate = errors.New("duplicate frame cursor")

func (s *store) put(r *source, a sample, g *gap) error {
	if (a.Track != "audio" && a.Track != "video") || a.Seq < 0 || len(a.Payload) == 0 || len(a.Payload) > 8<<20 {
		return errors.New("invalid sample")
	}
	tx, e := s.Begin()
	if e != nil {
		return e
	}
	defer tx.Rollback()
	if g != nil {
		if e = addGap(tx, *g); e != nil {
			return e
		}
	}
	if a.Epoch == r.Epoch+1 {
		if _, e = tx.Exec("INSERT INTO epochs VALUES(?,?,?,?,?)", r.ID, a.Epoch, a.Reason, r.Hash, nowUS()); e != nil {
			return e
		}
		if _, e = tx.Exec("UPDATE sources SET epoch=?,updated_wall_us=? WHERE source_id=? AND epoch=?", a.Epoch, nowUS(), r.ID, r.Epoch); e != nil {
			return e
		}
	}
	var current int
	if e = tx.QueryRow("SELECT epoch FROM sources WHERE source_id=?", r.ID).Scan(&current); e != nil {
		return e
	}
	if current != a.Epoch {
		return errors.New("stale writer epoch")
	}
	res, e := tx.Exec(`INSERT INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(source_id,epoch,essence,media_time_us) DO NOTHING`, r.ID, a.Epoch, a.Track, a.PTS, a.Seq, a.Duration, r.Hash, a.Reason, a.Payload, digest(a.Payload), a.Arrival, a.DTS)
	if e != nil {
		return e
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return duplicate
	}
	if _, e = tx.Exec(`INSERT INTO watermarks VALUES(?,?,?,?) ON CONFLICT DO UPDATE SET last_sequence=max(last_sequence,excluded.last_sequence)`, r.ID, a.Epoch, a.Track, a.Seq); e != nil {
		return e
	}
	if s.frames > 0 || s.bytes > 0 {
		if e = s.evict(tx, r.ID); e != nil {
			return e
		}
	}
	if e = tx.Commit(); e == nil {
		r.Epoch = a.Epoch
	}
	return e
}
func (s *store) evict(tx *sql.Tx, id string) error {
	var n, b int64
	if e := tx.QueryRow("SELECT count(*),coalesce(sum(length(payload)),0) FROM samples WHERE source_id=?", id).Scan(&n, &b); e != nil {
		return e
	}
	for (s.frames > 0 && n > s.frames) || (s.bytes > 0 && b > s.bytes) {
		var row, size int64
		g := gap{ID: id, Reason: "eviction", Count: 1}
		if e := tx.QueryRow("SELECT rowid,epoch,essence,media_time_us,sequence-1,length(payload) FROM samples WHERE source_id=? ORDER BY rowid LIMIT 1", id).Scan(&row, &g.Epoch, &g.Track, &g.Media, &g.After, &size); e != nil {
			return e
		}
		if e := addGap(tx, g); e != nil {
			return e
		}
		if _, e := tx.Exec("DELETE FROM samples WHERE rowid=?", row); e != nil {
			return e
		}
		if _, e := tx.Exec("UPDATE sources SET evicted_up_to_media_time_us=? WHERE source_id=?", g.Media, id); e != nil {
			return e
		}
		n--
		b -= size
	}
	return nil
}

const selectFrame = `SELECT rowid,epoch,essence,media_time_us,sequence,duration_us,discontinuity,payload,arrival_wall_us,dts_us,payload_sha256 FROM samples WHERE source_id=? `

func readSample(row *sql.Row) (sample, error) {
	var a sample
	var hash string
	e := row.Scan(&a.Row, &a.Epoch, &a.Track, &a.PTS, &a.Seq, &a.Duration, &a.Reason, &a.Payload, &a.Arrival, &a.DTS, &hash)
	if e == nil && digest(a.Payload) != hash {
		return a, errors.New("sample hash mismatch")
	}
	return a, e
}
func (s *store) after(id string, cursor int64) (sample, error) {
	return readSample(s.QueryRow(selectFrame+"AND rowid>? ORDER BY rowid LIMIT 1", id, cursor))
}
