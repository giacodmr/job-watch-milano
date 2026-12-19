-- Test only, SQLite in memory. Selected statements from jw_backend/migrations
-- at af24692b4f8eb44624bb7fc3334f697b93f5c8e2 (PR 68). No application migration.
CREATE TABLE IF NOT EXISTS jw_day (
  day TEXT PRIMARY KEY NOT NULL,
  due INTEGER NOT NULL,
  sealed INTEGER,
  partial INTEGER CHECK (partial IN (0,1)),
  selected INTEGER,
  delivery TEXT CHECK (delivery IN ('ready','sending','unknown','sent')),
  delivery_token TEXT UNIQUE,
  delivered INTEGER
);
-- statement-breakpoint
CREATE TABLE IF NOT EXISTS jw_item (
  id TEXT PRIMARY KEY NOT NULL,
  fp TEXT,
  day TEXT,
  revision TEXT UNIQUE,
  info TEXT CHECK (info IS NULL OR length(info)<=4096 AND json_valid(info)),
  lane TEXT CHECK (lane IN ('daily','history')),
  state TEXT CHECK (state IN ('pending','review','keep','protected','missing','unavailable')),
  lease TEXT,
  expires INTEGER,
  assessment TEXT CHECK (assessment IS NULL OR length(assessment)<=4096 AND json_valid(assessment)),
  edition TEXT REFERENCES jw_day(day),
  CHECK ((lease IS NULL)=(expires IS NULL)),
  CHECK (lease IS NULL OR state IN ('pending','review')),
  CHECK ((fp IS NULL)=(day IS NULL)),
  CHECK ((revision IS NULL)=(state IS NULL) AND (info IS NULL)=(state IS NULL)
    AND (lane IS NULL)=(state IS NULL)),
  CHECK (state IS NOT NULL OR (lease IS NULL AND assessment IS NULL AND edition IS NULL)),
  CHECK (state IS NULL OR fp IS NOT NULL)
);
-- statement-breakpoint
CREATE TABLE IF NOT EXISTS jw_personal (
  id TEXT NOT NULL REFERENCES jw_item(id),
  revision TEXT NOT NULL,
  fp TEXT NOT NULL,
  info TEXT NOT NULL,
  assessment TEXT,
  PRIMARY KEY(id,revision)
);
-- statement-breakpoint
CREATE TABLE IF NOT EXISTS jw_decision (
  event TEXT PRIMARY KEY NOT NULL,
  id TEXT NOT NULL,
  revision TEXT NOT NULL,
  action TEXT NOT NULL CHECK(action IN ('saved','applied','interview','offer','rejected','withdrawn')),
  at INTEGER NOT NULL,
  FOREIGN KEY(id,revision) REFERENCES jw_personal(id,revision)
);
-- statement-breakpoint
CREATE VIEW IF NOT EXISTS jw_save AS SELECT event,id,revision,action FROM jw_decision;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_save_insert INSTEAD OF INSERT ON jw_save
BEGIN
  INSERT INTO jw_personal(id,revision,fp,info,assessment)
    SELECT id,revision,fp,info,assessment FROM jw_item
    WHERE id=NEW.id AND revision=NEW.revision
    ON CONFLICT(id,revision) DO NOTHING;
  SELECT CASE WHEN NOT EXISTS (SELECT 1 FROM jw_personal WHERE id=NEW.id AND revision=NEW.revision)
    THEN raise(ABORT,'stale save') END;
  INSERT INTO jw_decision VALUES(NEW.event,NEW.id,NEW.revision,NEW.action,unixepoch());
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_freeze AFTER UPDATE OF sealed ON jw_day
WHEN OLD.sealed IS NULL AND NEW.sealed IS NOT NULL
BEGIN
  UPDATE jw_item SET edition=NEW.day WHERE state='keep' AND edition IS NULL;
END;
-- statement-breakpoint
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
CREATE TABLE IF NOT EXISTS jw_day_packet (
 token TEXT PRIMARY KEY NOT NULL, day TEXT NOT NULL REFERENCES jw_day(day)
);
-- statement-breakpoint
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
