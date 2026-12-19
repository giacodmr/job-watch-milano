-- Aggregate counters only. No postings, key lists, evaluations or operator credentials.
CREATE TABLE IF NOT EXISTS jw_scale_source (
 day TEXT NOT NULL, source TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
 throttled INTEGER NOT NULL DEFAULT 0, seconds INTEGER NOT NULL DEFAULT 0,
 started INTEGER, rows_seen INTEGER NOT NULL DEFAULT 0, pages INTEGER NOT NULL DEFAULT 0,
 checkpoints INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(day,source),
 FOREIGN KEY(day,source) REFERENCES jw_fetch(day,source)
);
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_scale_take AFTER UPDATE OF token ON jw_fetch
WHEN NEW.token IS NOT NULL AND NEW.token IS NOT OLD.token
BEGIN
 INSERT INTO jw_scale_source(day,source,attempts,started) VALUES(NEW.day,NEW.source,1,unixepoch())
 ON CONFLICT(day,source) DO UPDATE SET attempts=attempts+1,started=unixepoch();
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_scale_release AFTER UPDATE OF token ON jw_fetch
WHEN NEW.token IS NULL AND OLD.token IS NOT NULL
BEGIN
 UPDATE jw_scale_source SET seconds=seconds+max(0,unixepoch()-started),started=NULL,
 throttled=throttled+(NEW.code IS 'HTTP_429'),
 checkpoints=checkpoints+(NEW.code IN ('CONTINUE','VERIFIED'))
 WHERE day=NEW.day AND source=NEW.source;
END;
-- statement-breakpoint
CREATE TABLE IF NOT EXISTS jw_scale_window (
 slot TEXT PRIMARY KEY NOT NULL, requested TEXT NOT NULL, started INTEGER NOT NULL,
 finished INTEGER, state TEXT, used TEXT CHECK(used IS NULL OR json_valid(used))
);
