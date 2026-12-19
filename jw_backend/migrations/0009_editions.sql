-- Only new seals have a provable snapshot, including editions with zero selections.
CREATE TABLE IF NOT EXISTS jw_progress (
 day TEXT PRIMARY KEY REFERENCES jw_day(day),
 started INTEGER DEFAULT (unixepoch()), advanced INTEGER DEFAULT (unixepoch()),
 observed INTEGER DEFAULT 0, fresh INTEGER DEFAULT 0, modified INTEGER DEFAULT 0,
 unchanged INTEGER DEFAULT 0, filtered INTEGER DEFAULT 0, available INTEGER DEFAULT 0,
 evaluations INTEGER DEFAULT 0, second_reads INTEGER DEFAULT 0, receipts INTEGER DEFAULT 0,
 unavailable INTEGER DEFAULT 0, frozen INTEGER NOT NULL DEFAULT 0, consumed TEXT NOT NULL DEFAULT '{}'
);
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_started AFTER INSERT ON jw_day
BEGIN
 INSERT INTO jw_progress(day) VALUES(NEW.day);
END;
-- statement-breakpoint
-- An already open edition may complete after upgrade. Its earlier telemetry is unknown.
INSERT OR IGNORE INTO jw_progress(day,started,advanced,observed,fresh,modified,unchanged,
 filtered,available,evaluations,second_reads,receipts)
 SELECT day,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL FROM jw_day WHERE sealed IS NULL;
-- statement-breakpoint
CREATE TABLE IF NOT EXISTS jw_selection (
 day TEXT NOT NULL REFERENCES jw_day(day), id TEXT NOT NULL, revision TEXT NOT NULL,
 info TEXT NOT NULL, assessment TEXT NOT NULL, PRIMARY KEY(day,id)
);
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_selection_fixed BEFORE UPDATE ON jw_selection
BEGIN
 SELECT raise(ABORT,'immutable selection');
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_selection_preserved BEFORE DELETE ON jw_selection
BEGIN
 SELECT raise(ABORT,'immutable selection');
END;
-- statement-breakpoint
-- Only during collection. No inventory history or text. One row per distinct identity.
CREATE TABLE IF NOT EXISTS jw_seen (
 day TEXT NOT NULL REFERENCES jw_day(day), id TEXT NOT NULL,
 kind TEXT NOT NULL, filtered INTEGER NOT NULL, available INTEGER NOT NULL,
 PRIMARY KEY(day,id)
);
-- statement-breakpoint
CREATE VIEW IF NOT EXISTS jw_counts AS
 SELECT day,count(*) AS observed,sum(kind='new') AS fresh,sum(kind='modified') AS modified,
 sum(kind='unchanged') AS unchanged,sum(filtered) AS filtered,sum(available) AS available
 FROM jw_seen GROUP BY day;
-- statement-breakpoint
-- One statement for the observation and its counters, fenced by the source lease.
CREATE VIEW IF NOT EXISTS jw_scan AS SELECT token,NULL AS payload,NULL AS seen FROM jw_fetch;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_scan_write INSTEAD OF INSERT ON jw_scan
BEGIN
 SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM jw_fetch WHERE token=NEW.token AND expires>unixepoch())
   OR coalesce(json_array_length(NEW.seen),0) NOT BETWEEN 1 AND 20
   THEN raise(ABORT,'invalid scan') END;
 INSERT INTO jw_seen(day,id,kind,filtered,available)
 SELECT f.day,a.value->>'$[0]',a.value->>'$[1]',a.value->>'$[2]',a.value->>'$[3]'
 FROM jw_fetch f,json_each(NEW.seen) a WHERE f.token=NEW.token
 ON CONFLICT(day,id) DO UPDATE SET
   kind=CASE WHEN jw_seen.kind='new' THEN 'new' WHEN excluded.kind='modified' THEN 'modified'
             ELSE jw_seen.kind END,filtered=excluded.filtered,available=excluded.available;
 INSERT INTO jw_chunk(token,payload) SELECT NEW.token,NEW.payload WHERE json_array_length(NEW.payload)>0;
 UPDATE jw_progress SET advanced=unixepoch() WHERE day=(SELECT day FROM jw_fetch WHERE token=NEW.token);
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_source_progress AFTER UPDATE OF outcome,observed ON jw_fetch
BEGIN
 UPDATE jw_progress SET advanced=unixepoch() WHERE day=NEW.day;
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_detail_progress AFTER UPDATE OF state ON jw_item
WHEN NEW.state='missing' OR (OLD.state='missing' AND NEW.state='pending')
BEGIN
 UPDATE jw_seen SET available=(NEW.state='pending') WHERE day=NEW.day AND id=NEW.id;
 UPDATE jw_progress SET advanced=unixepoch() WHERE day=NEW.day AND frozen=0;
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_evaluated AFTER UPDATE OF assessment ON jw_item
WHEN NEW.assessment IS NOT NULL AND OLD.lane='daily' AND OLD.state IN ('review','pending')
BEGIN
 UPDATE jw_progress SET advanced=unixepoch(),evaluations=evaluations+1,
 second_reads=second_reads+(OLD.state='review') WHERE day=OLD.day AND frozen=0;
END;
-- statement-breakpoint
CREATE TABLE IF NOT EXISTS jw_day_packet (
 token TEXT PRIMARY KEY NOT NULL, day TEXT NOT NULL REFERENCES jw_day(day)
);
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_track_packet AFTER INSERT ON jw_packet
BEGIN
 INSERT INTO jw_day_packet(token,day)
 SELECT NEW.token,day FROM jw_item WHERE lease=NEW.token AND lane='daily' LIMIT 1;
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_count_packet AFTER UPDATE OF reply ON jw_packet
WHEN OLD.reply IS NULL AND NEW.reply IS NOT NULL
BEGIN
 UPDATE jw_progress SET receipts=receipts+1,advanced=unixepoch()
 WHERE day=(SELECT day FROM jw_day_packet WHERE token=NEW.token) AND frozen=0;
END;
-- statement-breakpoint
-- BEFORE avoids ordering dependencies on the original AFTER trigger jw_freeze.
CREATE TRIGGER IF NOT EXISTS jw_snapshot BEFORE UPDATE OF sealed ON jw_day
WHEN OLD.sealed IS NULL AND NEW.sealed IS NOT NULL
BEGIN
 INSERT INTO jw_selection(day,id,revision,info,assessment)
 SELECT NEW.day,id,revision,
   json_object('company',info->>'$.company','location',info->>'$.location',
               'title',info->>'$.title','canonical_url',info->>'$.canonical_url'),
   json_object('score',assessment->>'$.score','reason',assessment->>'$.reason',
               'salary',assessment->>'$.salary','seniority',assessment->>'$.seniority',
               'screening',assessment->>'$.screening','growth',assessment->>'$.growth')
 FROM jw_item WHERE state='keep' AND edition IS NULL;
 SELECT CASE WHEN changes() IS NOT NEW.selected THEN raise(ABORT,'selection mismatch') END;
 UPDATE jw_progress SET (observed,fresh,modified,unchanged,filtered,available)=
  (SELECT observed,fresh,modified,unchanged,filtered,available FROM jw_counts WHERE day=NEW.day)
  WHERE day=NEW.day AND started IS NOT NULL AND EXISTS(SELECT 1 FROM jw_seen WHERE day=NEW.day);
 UPDATE jw_progress SET frozen=1,advanced=NEW.sealed,unavailable=(
   SELECT count(*) FROM jw_item WHERE day=NEW.day AND lane='daily' AND state='unavailable'
 ) WHERE day=NEW.day;
 DELETE FROM jw_day_packet WHERE day=NEW.day;
 DELETE FROM jw_seen WHERE day=NEW.day;
END;
-- statement-breakpoint
-- The date prefix belongs to the operator's reservation, never to the semantic lease.
CREATE TRIGGER IF NOT EXISTS jw_consumption AFTER UPDATE OF units ON jw_budget
WHEN substr(NEW.token,11,1)='/'
BEGIN
 UPDATE jw_progress SET consumed=(
   SELECT json_group_object(u.key,u.value+coalesce(json_extract(consumed,'$.'||u.key),0))
   FROM json_each(NEW.units) u
 ) WHERE day=substr(NEW.token,1,10);
END;
-- statement-breakpoint
-- One bounded supervisor at a time. A crash releases ownership by expiry.
CREATE TABLE IF NOT EXISTS jw_control (
 slot INTEGER PRIMARY KEY CHECK(slot=1), owner TEXT NOT NULL, expires INTEGER NOT NULL
);
