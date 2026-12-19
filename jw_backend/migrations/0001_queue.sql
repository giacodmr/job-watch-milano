-- New private database only. Every mutation is a single SQLite statement.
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
CREATE UNIQUE INDEX IF NOT EXISTS jw_one_open ON jw_day((1)) WHERE sealed IS NULL;
-- statement-breakpoint
CREATE TABLE IF NOT EXISTS jw_source (
  day TEXT NOT NULL REFERENCES jw_day(day),
  source TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('waiting','retry','ok','partial','unavailable','integrity')),
  retry_at INTEGER,
  PRIMARY KEY(day,source),
  CHECK ((status='retry')=(retry_at IS NOT NULL))
);
-- statement-breakpoint
CREATE VIEW IF NOT EXISTS jw_plan AS SELECT day,due,NULL AS sources FROM jw_day;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_plan_insert INSTEAD OF INSERT ON jw_plan
BEGIN
  SELECT CASE WHEN coalesce(json_array_length(NEW.sources),0)=0
    THEN raise(ABORT,'empty plan') END;
  INSERT INTO jw_day(day,due) VALUES(NEW.day,NEW.due);
  INSERT INTO jw_source(day,source,status)
    SELECT NEW.day,value,'waiting' FROM json_each(NEW.sources);
END;
-- statement-breakpoint
-- No hidden rejected payload. Closed keys have neither fingerprint nor date.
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
CREATE INDEX IF NOT EXISTS jw_pending ON jw_item(lane,day,id,expires)
  WHERE state IN ('pending','review');
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_active_lease ON jw_item(lease) WHERE lease IS NOT NULL;
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_unresolved ON jw_item(lane,state) WHERE state IN ('missing','unavailable');
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_shortlist ON jw_item(edition,id) WHERE state='keep';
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
CREATE INDEX IF NOT EXISTS jw_events ON jw_decision(id,at);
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
-- Optimistic version is captured BEFORE retrieval. Late responses cannot replace newer work.
CREATE VIEW IF NOT EXISTS jw_observe AS
  SELECT id,fp,day,revision,info,lane,state,NULL AS expected,NULL AS source FROM jw_item;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_observe_insert INSTEAD OF INSERT ON jw_observe
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM jw_source s JOIN jw_day d USING(day)
    WHERE s.day=NEW.day AND s.source=NEW.source AND d.sealed IS NULL
      AND s.status IN ('waiting','retry')
  ) THEN raise(ABORT,'inactive source') END;
  SELECT CASE WHEN NEW.expected IS NOT (
    SELECT coalesce(revision,'drop:'||fp,'closed') FROM jw_item WHERE id=NEW.id
  ) THEN raise(ABORT,'stale observation') END;
  SELECT CASE WHEN NEW.state NOT IN ('pending','missing','reject') OR NEW.state IS NULL
    OR NEW.fp IS NULL OR NEW.revision IS NULL THEN raise(ABORT,'invalid observation') END;
  INSERT INTO jw_item(id,fp,day,revision,info,lane,state)
    VALUES(NEW.id,NEW.fp,NEW.day,NEW.revision,NEW.info,NEW.lane,
      CASE WHEN NEW.state='reject' THEN 'protected' ELSE NEW.state END)
    ON CONFLICT(id) DO UPDATE SET
      fp=excluded.fp,day=excluded.day,revision=excluded.revision,info=excluded.info,
      lane=excluded.lane,state=excluded.state,lease=NULL,expires=NULL,assessment=NULL,edition=NULL
    WHERE jw_item.fp IS NOT excluded.fp
       OR (jw_item.state IN ('missing','unavailable') AND NEW.state!='missing');
  UPDATE jw_item SET revision=NULL,info=NULL,lane=NULL,state=NULL
    WHERE id=NEW.id AND revision=NEW.revision AND NEW.state='reject'
      AND NOT EXISTS(SELECT 1 FROM jw_personal WHERE id=NEW.id AND revision=NEW.revision);
END;
-- statement-breakpoint
-- Receipts retain only an opaque token, a digest and aggregate counts.
CREATE TABLE IF NOT EXISTS jw_receipt (
  token TEXT PRIMARY KEY NOT NULL,
  digest TEXT NOT NULL,
  n INTEGER NOT NULL,
  at INTEGER NOT NULL
);
-- statement-breakpoint
CREATE VIEW IF NOT EXISTS jw_submit AS SELECT token,digest,NULL AS answers FROM jw_receipt;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_submit_insert INSTEAD OF INSERT ON jw_submit
BEGIN
  SELECT CASE WHEN EXISTS(SELECT 1 FROM jw_receipt WHERE token=NEW.token AND digest<>NEW.digest)
    THEN raise(ABORT,'conflicting receipt') END;
  SELECT CASE WHEN EXISTS(SELECT 1 FROM jw_receipt WHERE token=NEW.token) THEN raise(IGNORE) END;
  SELECT CASE WHEN coalesce(json_array_length(NEW.answers),0) NOT BETWEEN 1 AND 20
    OR json_array_length(NEW.answers)<>(
      SELECT count(DISTINCT j.id) FROM json_each(NEW.answers) a
      JOIN jw_item j ON j.revision=a.value->>'$.revision'
      WHERE j.lease=NEW.token AND j.expires>unixepoch()
        AND j.state IN ('pending','review')
        AND a.value->>'$.decision' IN ('keep','drop','review')
        AND (j.state!='review' OR a.value->>'$.decision'!='review')
        AND json_type(a.value,'$.score')='integer' AND a.value->>'$.score' BETWEEN 0 AND 100
        AND length(trim(a.value->>'$.reason')) BETWEEN 1 AND 500
        AND (a.value->>'$.decision'!='keep' OR a.value->>'$.score'>=j.info->>'$.threshold')
    ) THEN raise(ABORT,'invalid or stale batch') END;
  UPDATE jw_item
    SET state=CASE a.value->>'$.decision'
          WHEN 'drop' THEN 'protected' ELSE a.value->>'$.decision' END,
        assessment=a.value,lease=NULL,expires=NULL
    FROM json_each(NEW.answers) a
    WHERE jw_item.revision=a.value->>'$.revision' AND jw_item.lease=NEW.token;
  INSERT INTO jw_receipt VALUES(NEW.token,NEW.digest,json_array_length(NEW.answers),unixepoch());
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_result AFTER UPDATE OF assessment ON jw_item
WHEN NEW.assessment IS NOT NULL
BEGIN
  UPDATE jw_personal SET assessment=NEW.assessment
    WHERE id=NEW.id AND revision=NEW.revision;
  UPDATE jw_item SET revision=NULL,info=NULL,lane=NULL,state=NULL,assessment=NULL
    WHERE id=NEW.id AND NEW.state='protected'
      AND NOT EXISTS(SELECT 1 FROM jw_personal WHERE id=NEW.id AND revision=NEW.revision);
END;
