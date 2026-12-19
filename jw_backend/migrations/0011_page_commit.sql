-- Count an accepted page and advance (or close) its source in one transaction.
-- A NULL cursor means the last page. Never use this for failed or sampled pages.
CREATE VIEW IF NOT EXISTS jw_page_commit AS
 SELECT token,NULL AS cursor,observed,NULL AS inventory_rows FROM jw_fetch;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_page_commit_write INSTEAD OF INSERT ON jw_page_commit
BEGIN
 SELECT CASE WHEN typeof(NEW.inventory_rows)!='integer' OR NEW.inventory_rows<0
      OR typeof(NEW.observed)!='integer' OR NEW.observed<0
      THEN raise(ABORT,'invalid page counts') END;
 UPDATE jw_scale_source SET rows_seen=rows_seen+NEW.inventory_rows,pages=pages+1
 WHERE (day,source)=(SELECT day,source FROM jw_fetch
    WHERE token=NEW.token AND expires>unixepoch());
 SELECT CASE WHEN changes()<>1 THEN raise(ABORT,'unowned page') END;
 INSERT INTO jw_advance(token,cursor,observed)
 SELECT NEW.token,NEW.cursor,NEW.observed WHERE NEW.cursor IS NOT NULL;
 UPDATE jw_fetch SET token=NULL,expires=NULL,last_token=NEW.token,
   outcome='ok',code='VERIFIED',cooldown=NULL,observed=NEW.observed
 WHERE NEW.cursor IS NULL AND token=NEW.token AND expires>unixepoch();
 SELECT CASE WHEN NEW.cursor IS NULL AND changes()<>1 THEN raise(ABORT,'stale final page') END;
END;
