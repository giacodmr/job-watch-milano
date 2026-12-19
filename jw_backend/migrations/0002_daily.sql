-- Only one open edition. Its source manifest is created in the same statement.
CREATE VIEW IF NOT EXISTS jw_health AS
SELECT d.day,d.due,
 (SELECT count(*) FROM jw_source WHERE day=d.day AND status IN ('waiting','retry','integrity')) AS blockers,
 (SELECT count(*) FROM jw_source WHERE day=d.day AND status IN ('partial','unavailable')) AS failed,
 (SELECT count(*) FROM jw_item WHERE state IN ('pending','review') AND lane='daily') AS work,
 (SELECT count(*) FROM jw_item WHERE state IN ('pending','review') AND lane='history') AS backlog,
 (SELECT count(*) FROM jw_item WHERE state='missing' AND lane='daily') AS missing,
 (SELECT count(*) FROM jw_item WHERE state='unavailable' AND lane='daily' AND day=d.day) AS unavailable,
 (SELECT count(*) FROM jw_item WHERE state='keep' AND edition IS NULL) AS ready
FROM jw_day d WHERE d.sealed IS NULL;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_freeze AFTER UPDATE OF sealed ON jw_day
WHEN OLD.sealed IS NULL AND NEW.sealed IS NOT NULL
BEGIN
  UPDATE jw_item SET edition=NEW.day WHERE state='keep' AND edition IS NULL;
END;
