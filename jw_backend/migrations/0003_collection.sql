-- Only plans created by jw_collection opt into the collector. No edits to existing plans.
CREATE TABLE IF NOT EXISTS jw_fetch (
  day TEXT NOT NULL,
  source TEXT NOT NULL,
  route TEXT NOT NULL,
  bucket TEXT NOT NULL,
  priority INTEGER NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0,
  token TEXT UNIQUE,
  expires INTEGER,
  last_token TEXT,
  outcome TEXT CHECK(outcome IN ('ok','retry','unavailable','partial','integrity')),
  code TEXT,
  cooldown INTEGER,
  observed INTEGER NOT NULL DEFAULT 0,
  PRIMARY KEY(day,source),
  FOREIGN KEY(day,source) REFERENCES jw_source(day,source),
  CHECK ((token IS NULL)=(expires IS NULL))
);
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_bucket_active ON jw_fetch(bucket,expires) WHERE expires IS NOT NULL;
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_bucket_pause ON jw_fetch(bucket,cooldown) WHERE cooldown IS NOT NULL;
-- statement-breakpoint
CREATE VIEW IF NOT EXISTS jw_collection AS SELECT day,due,NULL AS routes FROM jw_day;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_collection_start INSTEAD OF INSERT ON jw_collection
BEGIN
  INSERT INTO jw_plan(day,due,sources)
    SELECT NEW.day,NEW.due,json_group_array(value->>'$.name') FROM json_each(NEW.routes);
  INSERT INTO jw_fetch(day,source,route,bucket,priority)
    SELECT NEW.day,value->>'$.name',value->>'$.route',value->>'$.bucket',key
    FROM json_each(NEW.routes);
END;
-- statement-breakpoint
-- The persisted 429 window is shared by the same endpoint even across editions.
CREATE VIEW IF NOT EXISTS jw_due AS
SELECT f.day,f.source,f.priority,f.route
FROM jw_fetch f JOIN jw_source s USING(day,source) JOIN jw_day d USING(day)
WHERE d.sealed IS NULL AND s.status IN ('waiting','retry')
  AND coalesce(s.retry_at,0)<=unixepoch()
  AND coalesce(f.expires,0)<=unixepoch()
  AND NOT EXISTS (SELECT 1 FROM jw_fetch a WHERE a.bucket=f.bucket AND a.expires>unixepoch())
  AND NOT EXISTS (SELECT 1 FROM jw_fetch c WHERE c.bucket=f.bucket AND c.code='HTTP_429' AND c.cooldown>unixepoch());
-- statement-breakpoint
-- A late collector cannot inject results into its successor's attempt.
CREATE VIEW IF NOT EXISTS jw_chunk AS SELECT token,NULL AS payload FROM jw_fetch;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_chunk_write INSTEAD OF INSERT ON jw_chunk
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM jw_fetch WHERE token=NEW.token AND expires>unixepoch()
  ) THEN raise(ABORT,'stale source lease') END;
  SELECT CASE WHEN coalesce(json_array_length(NEW.payload),0) NOT BETWEEN 1 AND 20
    THEN raise(ABORT,'bad chunk') END;
  INSERT INTO jw_observe(id,fp,day,revision,info,lane,state,expected,source)
    SELECT a.value->>'$[0]', a.value->>'$[1]', f.day, a.value->>'$[3]',
           a.value->>'$[4]', a.value->>'$[5]', a.value->>'$[6]',
           nullif(a.value->>'$[7]',''), f.source
    FROM jw_fetch f,json_each(NEW.payload) a WHERE f.token=NEW.token;
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_fetch_release AFTER UPDATE OF last_token ON jw_fetch
WHEN NEW.last_token IS NOT NULL
BEGIN
  UPDATE jw_source SET status=NEW.outcome,
    retry_at=CASE WHEN NEW.outcome='retry' THEN NEW.cooldown END
    WHERE day=NEW.day AND source=NEW.source AND status IN ('waiting','retry');
  SELECT CASE WHEN changes()<>1 THEN raise(ABORT,'inactive source') END;
END;
