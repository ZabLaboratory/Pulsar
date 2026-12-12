CREATE TABLE IF NOT EXISTS sources (
  source_id TEXT PRIMARY KEY,
  logical_name TEXT UNIQUE NOT NULL,
  epoch INTEGER NOT NULL,
  clock_domain TEXT NOT NULL,
  format_hash TEXT NOT NULL,
  essence_set TEXT NOT NULL,
  transport TEXT NOT NULL,
  redundant_legs TEXT NOT NULL DEFAULT '[]',
  admission_state TEXT NOT NULL,
  health TEXT NOT NULL,
  jitter_us REAL,
  last_seen_wall_us INTEGER,
  evicted_up_to_media_time_us INTEGER,
  created_wall_us INTEGER NOT NULL,
  updated_wall_us INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS epochs (
  source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
  reason TEXT NOT NULL, format_hash TEXT NOT NULL,
  started_wall_us INTEGER NOT NULL,
  PRIMARY KEY (source_id, epoch)
);
CREATE TABLE IF NOT EXISTS samples (
  source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
  essence TEXT NOT NULL DEFAULT 'video',
  media_time_us INTEGER NOT NULL, sequence INTEGER NOT NULL,
  duration_us INTEGER NOT NULL, format_hash TEXT NOT NULL,
  discontinuity TEXT NOT NULL, payload BLOB NOT NULL,
  payload_sha256 TEXT NOT NULL, arrival_wall_us INTEGER NOT NULL,
  dts_us INTEGER,
  PRIMARY KEY (source_id, epoch, essence, media_time_us)
);
CREATE INDEX IF NOT EXISTS idx_samples_seq
  ON samples(source_id, epoch, essence, sequence);
CREATE TABLE IF NOT EXISTS gaps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT NOT NULL, epoch INTEGER NOT NULL,
  after_sequence INTEGER NOT NULL, missing_count INTEGER NOT NULL,
  media_time_us INTEGER NOT NULL, reason TEXT NOT NULL,
  essence TEXT NOT NULL DEFAULT 'video'
);
CREATE INDEX IF NOT EXISTS idx_gaps_track ON gaps(source_id, epoch, essence, after_sequence);
CREATE TABLE IF NOT EXISTS watermarks(
    source_id TEXT NOT NULL, epoch INTEGER NOT NULL, essence TEXT NOT NULL,
    last_sequence INTEGER NOT NULL, PRIMARY KEY(source_id,epoch,essence)
);
