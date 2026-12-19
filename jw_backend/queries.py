"""Statements for both SQLite and D1. All caller values are bound as strings."""

PLAN = 'INSERT INTO jw_plan(day,due,sources) VALUES(?,cast(? AS INTEGER),?)'
HEAD = """SELECT coalesce(revision,'drop:'||fp,'closed') AS version,fp,state
          FROM jw_item WHERE id=?"""
OBSERVE = """INSERT INTO jw_observe(id,fp,day,revision,info,lane,state,expected,source)
VALUES(?1,?2,?3,?4,?5,?6,?7,nullif(?8,''),?9)"""
SOURCE = """UPDATE jw_source SET status=?3,retry_at=cast(nullif(?4,'') AS INTEGER)
WHERE day=?1 AND source=?2 AND status IN ('waiting','retry','integrity')
AND EXISTS(SELECT 1 FROM jw_day WHERE day=?1 AND sealed IS NULL)
RETURNING status"""
UNAVAILABLE = """UPDATE jw_item SET state='unavailable'
WHERE revision=? AND state='missing' RETURNING id"""
CLOSE = """UPDATE jw_item SET fp=NULL,day=NULL,revision=NULL,info=NULL,lane=NULL,
state=NULL,lease=NULL,expires=NULL,assessment=NULL,edition=NULL
WHERE id=?1 AND revision=?2 AND ?3='confirmed_closed'
RETURNING id"""
SAVE = 'INSERT INTO jw_save(event,id,revision,action) VALUES(?,?,?,?)'
CLAIM = """UPDATE jw_item SET lease=?1,expires=unixepoch()+cast(?2 AS INTEGER)
WHERE id IN (
  SELECT id FROM jw_item WHERE state IN ('pending','review') AND lane=?3
  AND (expires IS NULL OR expires<=unixepoch())
  ORDER BY day,id LIMIT min(20,max(1,cast(?4 AS INTEGER)))
) AND NOT EXISTS(SELECT 1 FROM jw_item WHERE lease=?1)
  AND NOT EXISTS(SELECT 1 FROM jw_receipt WHERE token=?1)
RETURNING id,revision,info,state,expires"""
RESUME = """SELECT id,revision,info,state,expires FROM jw_item
WHERE lease=? AND expires>unixepoch() ORDER BY id"""
SUBMIT = 'INSERT INTO jw_submit(token,digest,answers) VALUES(?,?,?)'
RECEIPT = 'SELECT digest,n,at FROM jw_receipt WHERE token=?'
HEALTH = 'SELECT * FROM jw_health'
SEAL = """UPDATE jw_day SET sealed=unixepoch(),delivery='ready',
 partial=(h.failed+h.unavailable>0),selected=h.ready
FROM jw_health h WHERE jw_day.day=?1 AND h.day=?1 AND jw_day.sealed IS NULL
 AND cast(?2 AS INTEGER)<=unixepoch() AND h.blockers+h.work+h.missing=0
 AND NOT EXISTS (SELECT 1 FROM jw_day_packet a LEFT JOIN jw_packet k USING(token)
  LEFT JOIN jw_receipt r USING(token) WHERE a.day=?1 AND
   (k.token IS NULL OR (k.reply IS NULL)!=(r.digest IS NULL)
    OR (k.reply IS NOT NULL AND k.n IS NOT r.n)))
RETURNING day,sealed,partial,selected"""
REPORT = """SELECT id,revision,info,assessment FROM jw_item WHERE edition=? AND state='keep'
ORDER BY assessment->>'$.score' DESC,id"""
SEND = """UPDATE jw_day SET delivery='sending',delivery_token=?2
WHERE day=?1 AND delivery='ready' AND due<=unixepoch()
AND selected=(SELECT count(*) FROM jw_item WHERE edition=?1 AND state='keep')
RETURNING day,delivery_token"""
UNKNOWN = """UPDATE jw_day SET delivery='unknown' WHERE delivery_token=? AND delivery='sending'
RETURNING day"""
CONFIRM = """UPDATE jw_day SET delivery='sent',delivered=unixepoch()
WHERE delivery_token=? AND delivery IN ('sending','unknown') RETURNING day"""
LOST = """UPDATE jw_item SET state='missing',lease=NULL,expires=NULL,assessment=NULL
WHERE revision=?1 AND lease=?2 AND expires>unixepoch() RETURNING id"""
NEXT = """SELECT day,partial,selected,sealed FROM jw_day
WHERE delivery='ready' ORDER BY day LIMIT 1"""
PURGE = 'DELETE FROM jw_receipt WHERE at<unixepoch()-604800'
