"""Read-only Nexi Oracle Candidate Experience cross-check for country-only Italy.

Enumerate the currently advertised global inventory and inspect live
country-only Italian records for role-specific city evidence. Probe the
public, documented CE detail REST resource without authentication/bypass.
"""
import json
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import collector as c
HOST="fa-ewwx-saasfaprod1.fa.ocs.oraclecloud.com"
SITE="CX_1"
from nexi_collector import confirmed_target_city

def main():
    rows=[];seen=set();offset=0;total=None
    for page in range(10):
        response,_=c.oracle_get_page(HOST,SITE,offset)
        root=c.oracle_extract_root(response)
        recs=root.get("requisitionList")
        if not isinstance(recs,list):raise RuntimeError("Oracle missing requisitionList")
        reported = int(root.get("TotalJobsCount"))
        if total is not None and reported != total:
            raise RuntimeError("Oracle inventory changed during pagination")
        total = reported
        for row in recs:
            sid=c.oracle_source_id(row)
            if not sid or sid in seen:raise RuntimeError("Oracle missing or duplicate requisition ID")
            seen.add(sid);rows.append(row)
        if len(rows)>=total:break
        if not recs:raise RuntimeError("Oracle stopped early")
        offset+=len(recs)
    if total!=len(rows) or total!=len(seen):raise RuntimeError("Oracle global ID count mismatch")
    italy=[r for r in rows if
        (str(r.get("PrimaryLocationCountry") or "").lower() in {"it","italy","italia"} or
         str(r.get("PrimaryLocation") or "").lower() in {"italy","italia"}) and
         not c.location_matches(c.oracle_location(r),"Nexi")]
    print("NEXI_GLOBAL " + json.dumps({
        "total": total, "unique": len(seen), "italy_country_only": len(italy),
    }))
    confirmed = 0
    unavailable = 0
    for row in italy:
        try:
            confirmed += bool(confirmed_target_city(row, HOST, SITE))
        except c.NotCheckable:
            unavailable += 1
    print("NEXI_CITY " + json.dumps({
        "checked": len(italy), "target_city_confirmed": confirmed, "details_unavailable": unavailable,
    }))
    if unavailable:
        raise SystemExit("Current role detail unavailable")


if __name__ == "__main__":
    main()
