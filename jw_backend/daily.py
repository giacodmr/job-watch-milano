"""Private, read-only preview. Never sends, marks delivered or displays a JD."""
import json
from urllib.parse import urlsplit

from . import backend as b, service

# Freeze selection, count and application checks in one statement, even for zero jobs.
PREVIEW = """WITH first_ready AS (
 SELECT day,partial,selected,frozen FROM jw_day LEFT JOIN jw_progress USING(day)
 WHERE sealed IS NOT NULL AND ((?1='' AND delivery='ready') OR day=?1) ORDER BY day LIMIT 1
)
SELECT d.day,d.partial,d.selected,d.frozen,j.info,j.assessment,
 CASE WHEN live.fp IS NULL THEN 'closed' WHEN live.revision IS NOT j.revision THEN 'changed'
      ELSE 'original' END AS current_state,
 EXISTS(SELECT 1 FROM jw_decision a WHERE a.id=j.id AND a.action!='saved') AS handled,
 EXISTS(SELECT 1 FROM jw_decision a WHERE a.id=j.id AND a.action='saved') AS saved
FROM first_ready d LEFT JOIN jw_selection j USING(day) LEFT JOIN jw_item live ON live.id=j.id
ORDER BY j.assessment->>'$.score' DESC,j.id"""


def preview(run, *, day=None):
    rows = run(b.command(PREVIEW,'' if day is None else b.checked(day,10)))
    if not rows:
        return None
    edition = rows[0]
    if not edition['frozen']:
        raise service.Paused('historical snapshot unavailable before migration 0009')
    entries = [r for r in rows if r['info'] is not None]
    if len(entries) != edition['selected']:
        raise service.Paused('edition changed, reconcile before delivery')
    result = dict(day=edition['day'],partial=bool(edition['partial']),new=[],saved=[],handled=0)
    for row in entries:
        if row['handled'] and day is None:
            result['handled'] += 1
            continue
        info, assessment = json.loads(row['info']), json.loads(row['assessment'])
        link = urlsplit(info['canonical_url'])
        if link.scheme!='https' or not link.hostname or link.username or link.password or link.fragment:
            raise service.Paused('invalid application link')
        fields = {k:info[k] for k in ('company','location','title','canonical_url')}
        for k in ('score','reason','salary','seniority','screening','growth'):
            fields[k] = assessment.get(k)
        fields['current_state'] = row['current_state']
        if row['handled']:
            result['handled'] += 1
            result.setdefault('already_handled', []).append(fields)
        else:
            result['saved' if row['saved'] else 'new'].append(fields)
    return result
