-- Opaque binding only. No job ids, text, answers or provider credentials.
CREATE TABLE IF NOT EXISTS jw_packet (
  batch TEXT PRIMARY KEY NOT NULL,
  token TEXT NOT NULL UNIQUE,
  n INTEGER NOT NULL CHECK(n BETWEEN 1 AND 20),
  expires INTEGER NOT NULL,
  reply TEXT
);
-- statement-breakpoint
CREATE INDEX IF NOT EXISTS jw_packet_expiry ON jw_packet(expires);
-- statement-breakpoint
CREATE VIEW IF NOT EXISTS jw_accept AS
 SELECT batch,reply,NULL AS digest,NULL AS answers FROM jw_packet;
-- statement-breakpoint
CREATE TRIGGER IF NOT EXISTS jw_accept_reply INSTEAD OF INSERT ON jw_accept
BEGIN
  SELECT CASE WHEN NOT EXISTS (
    SELECT 1 FROM jw_packet p
    WHERE p.batch=NEW.batch AND p.reply IS NULL AND p.expires>unixepoch()
      AND p.n=json_array_length(NEW.answers)
      AND p.n=(SELECT count(*) FROM jw_item WHERE lease=p.token AND expires>unixepoch())
      AND NOT EXISTS(SELECT 1 FROM jw_receipt WHERE token=p.token)
  ) THEN raise(ABORT,'invalid or superseded packet') END;
  INSERT INTO jw_submit(token,digest,answers)
    SELECT token,NEW.digest,NEW.answers FROM jw_packet WHERE batch=NEW.batch;
  UPDATE jw_packet SET reply=NEW.reply WHERE batch=NEW.batch;
END;
