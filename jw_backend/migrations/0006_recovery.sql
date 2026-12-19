-- Only a transient reference to a daily item. Discard when the item leaves missing.
CREATE TABLE IF NOT EXISTS jw_recovery (
  revision TEXT PRIMARY KEY NOT NULL,
  token TEXT UNIQUE,
  due INTEGER NOT NULL,
  failures INTEGER NOT NULL DEFAULT 0 CHECK(failures>=0)
);
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_recovery_clear AFTER UPDATE OF revision,state ON jw_item
WHEN OLD.state='missing' AND (OLD.revision IS NOT NEW.revision OR NEW.state IS NOT 'missing')
BEGIN
  DELETE FROM jw_recovery WHERE revision=OLD.revision;
END;
