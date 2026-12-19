-- Reserve BEFORE PUT. Only a committed item may publish the handle.
CREATE TABLE IF NOT EXISTS jw_document (
  handle TEXT PRIMARY KEY NOT NULL,
  phase TEXT NOT NULL CHECK(phase IN ('staged','live','garbage','deleting')),
  due INTEGER,
  created INTEGER NOT NULL DEFAULT (unixepoch()),
  CHECK ((phase='live')=(due IS NULL))
);
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_cleanup ON jw_document(due) WHERE due IS NOT NULL;
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_personal_doc ON jw_personal(info->>'$.document');
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_current_doc ON jw_item(info->>'$.document');
-- statement-breakpoint
CREATE VIEW IF NOT EXISTS jw_attach AS SELECT handle,NULL AS revision,NULL AS fp FROM jw_document;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_attach_document INSTEAD OF INSERT ON jw_attach
WHEN substr(NEW.handle,1,4)='jd1_'
BEGIN
  SELECT CASE WHEN length(NEW.handle)<>118 OR length(NEW.revision)<>32
    OR substr(NEW.handle,5,32) IS NOT NEW.revision
    OR substr(NEW.handle,38,64) IS NOT substr(NEW.fp,-64)
    THEN raise(ABORT,'invalid document binding') END;
  UPDATE jw_document SET phase='live',due=NULL
    WHERE handle=NEW.handle AND phase='staged' AND due>unixepoch();
  SELECT CASE WHEN changes()<>1 THEN raise(ABORT,'unreserved document') END;
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_doc_new AFTER INSERT ON jw_item
BEGIN
  INSERT INTO jw_attach VALUES(NEW.info->>'$.document',NEW.revision,NEW.fp);
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_doc_replace AFTER UPDATE OF info ON jw_item
WHEN (OLD.info->>'$.document') IS NOT (NEW.info->>'$.document')
BEGIN
  INSERT INTO jw_attach VALUES(NEW.info->>'$.document',NEW.revision,NEW.fp);
  -- A save made before retrieval can acquire the first JD of this revision.
  UPDATE jw_personal SET info=NEW.info,fp=NEW.fp
    WHERE id=NEW.id AND revision=NEW.revision AND OLD.revision=NEW.revision
      AND (info->>'$.document') IS (OLD.info->>'$.document');
  UPDATE jw_document SET phase='garbage',due=unixepoch()
    WHERE handle=OLD.info->>'$.document' AND phase='live'
      AND NOT EXISTS(SELECT 1 FROM jw_personal WHERE info->>'$.document'=jw_document.handle);
END;
-- statement-breakpoint
-- Repair a detached personal copy only with the same digest, never today's edited JD.
CREATE TRIGGER IF NOT EXISTS jw_doc_personal AFTER UPDATE OF info ON jw_personal
WHEN (OLD.info->>'$.document') IS NOT (NEW.info->>'$.document')
 AND NOT EXISTS (SELECT 1 FROM jw_item WHERE id=NEW.id AND revision=NEW.revision)
BEGIN
  SELECT CASE WHEN OLD.fp IS NOT NEW.fp OR OLD.info->>'$.document' IS NULL
    THEN raise(ABORT,'invalid personal repair') END;
  INSERT INTO jw_attach VALUES(NEW.info->>'$.document',NEW.revision,NEW.fp);
  UPDATE jw_document SET phase='garbage',due=unixepoch()
    WHERE handle=OLD.info->>'$.document' AND phase='live';
END;
-- statement-breakpoint
CREATE TABLE IF NOT EXISTS jw_detail_pause (
  host TEXT PRIMARY KEY NOT NULL,
  until_at INTEGER NOT NULL
);
