-- One acknowledged boundary per source. Only routing state and identity hashes.
CREATE TABLE IF NOT EXISTS jw_cursor (
 day TEXT NOT NULL, source TEXT NOT NULL, pages INTEGER NOT NULL,
 cursor TEXT NOT NULL CHECK(json_valid(cursor) AND length(cursor)<=400000),
 observed INTEGER NOT NULL CHECK(observed>=0),
 PRIMARY KEY(day,source), FOREIGN KEY(day,source) REFERENCES jw_fetch(day,source)
);
-- statement-breakpoint
CREATE VIEW IF NOT EXISTS jw_advance AS
 SELECT token,NULL AS cursor,observed FROM jw_fetch;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_checkpoint INSTEAD OF INSERT ON jw_advance
BEGIN
 INSERT INTO jw_cursor(day,source,pages,cursor,observed)
 SELECT day,source,1,NEW.cursor,NEW.observed FROM jw_fetch
 WHERE token=NEW.token AND expires>unixepoch()
 ON CONFLICT(day,source) DO UPDATE SET pages=pages+1,cursor=NEW.cursor,observed=NEW.observed;
 SELECT CASE WHEN changes()<>1 THEN raise(ABORT,'stale page') END;
 -- A successful continuation is not another failure. Leave the source blocking SEAL.
 UPDATE jw_fetch SET token=NULL,expires=NULL,attempts=0,observed=NEW.observed,
   code='CONTINUE',cooldown=NULL
 WHERE token=NEW.token;
END;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_cursor_finished AFTER UPDATE OF outcome ON jw_fetch
WHEN NEW.outcome IN ('ok','partial','unavailable')
BEGIN
 DELETE FROM jw_cursor WHERE day=NEW.day AND source=NEW.source;
END;
-- statement-breakpoint
-- Bind each of the four sample slots to an identity before any detail access.
CREATE TABLE IF NOT EXISTS jw_sample (
 day TEXT NOT NULL, source TEXT NOT NULL, digest TEXT NOT NULL,
 PRIMARY KEY(day,source,digest), FOREIGN KEY(day,source) REFERENCES jw_fetch(day,source)
);
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_sample_finished AFTER UPDATE OF outcome ON jw_fetch
WHEN NEW.outcome IN ('ok','partial','unavailable')
BEGIN
 DELETE FROM jw_sample WHERE day=NEW.day AND source=NEW.source;
END;
