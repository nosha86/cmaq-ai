#!/usr/bin/env python3
"""Google historical air quality archive, Python 3.9+, standard library only."""
import argparse
import csv
import gzip
import hashlib
import json
import logging
import math
import os
import sqlite3
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

UTC = timezone.utc
PACIFIC = ZoneInfo("America/Los_Angeles")
START = datetime(2027, 1, 1, tzinfo=UTC)
END = datetime(2028, 1, 1, tzinfo=UTC)
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
POLS = ("no2", "o3", "pm25", "pm10", "so2", "co")
URL = "https://airquality.googleapis.com/v1/history:lookup"
DAILY = 280
MONTHLY = 8500
LOG = logging.getLogger("google-aq")


def stamp(t):
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(t):
    return datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(UTC)


def utcnow():
    return datetime.now(UTC)


def blocks():
    a = START
    while a < END:
        b = min(a + 7 * DAY, END)
        yield a, b
        a = b


def expected(a, b):
    return {stamp(a + i * HOUR) for i in range(int((b-a)/HOUR))}


def site_id(s):
    return hashlib.sha256((s["Network"] + "\0" + s["Station"]).encode()).hexdigest()[:20]


def read_sites(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        rd = csv.DictReader(f)
        needed = {"Station", "Station_Name", "Station_Type_Network",
                  "Station_Type_Analysis", "Network", "Lat", "Long", "Region"}
        if not needed.issubset(rd.fieldnames or []):
            raise ValueError("Missing station metadata columns: " +
                             str(sorted(needed-set(rd.fieldnames or []))))
        rows = list(rd)
    seen = set()
    for s in rows:
        for k in ("Station", "Network"):
            s[k] = s[k].strip()
            if not s[k]:
                raise ValueError("Blank station or network")
        lat, lon = float(s["Lat"]), float(s["Long"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError("Invalid coordinates")
        k = site_id(s)
        if k in seen:
            raise ValueError("Duplicate Network/Station: " + s["Network"] + "/" + s["Station"])
        seen.add(k)
    if not rows:
        raise ValueError("No stations")
    return sorted(rows, key=lambda s: (s["Network"], s["Station"]))


def atomic_gzip(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    os.close(fd)
    try:
        with gzip.open(tmp, "wt", encoding="utf-8") as f:
            json.dump(obj, f, separators=(",", ":"), allow_nan=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def db_open(root):
    state = root / "state"
    state.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(state / "ledger.sqlite", timeout=60)
    db.execute("PRAGMA synchronous=FULL")
    db.executescript("""
    CREATE TABLE IF NOT EXISTS calls(
      id INTEGER PRIMARY KEY, utc TEXT NOT NULL, pacific_day TEXT NOT NULL,
      pacific_month TEXT NOT NULL, task TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS calls_day ON calls(pacific_day);
    CREATE INDEX IF NOT EXISTS calls_month ON calls(pacific_month);
    CREATE TABLE IF NOT EXISTS tasks(
      task TEXT PRIMARY KEY, last_day TEXT NOT NULL, tries INTEGER NOT NULL,
      complete INTEGER NOT NULL);
    """)
    return db


class StopRun(Exception):
    pass


class RetryLater(Exception):
    pass


def counts(db, now):
    p = now.astimezone(PACIFIC)
    d, m = p.strftime("%Y-%m-%d"), p.strftime("%Y-%m")
    return (db.execute("SELECT count(*) FROM calls WHERE pacific_day=?", (d,)).fetchone()[0],
            db.execute("SELECT count(*) FROM calls WHERE pacific_month=?", (m,)).fetchone()[0])


def reserve(db, task, now=None, daily=DAILY, monthly=MONTHLY):
    """Count every attempted HTTP call before it is sent, even failed calls."""
    now = now or utcnow()
    p = now.astimezone(PACIFIC)
    db.execute("BEGIN IMMEDIATE")
    try:
        d, m = counts(db, now)
        if d >= daily or m >= monthly:
            raise StopRun("Local request limit reached; no additional calls sent")
        cur = db.execute("INSERT INTO calls(utc,pacific_day,pacific_month,task) VALUES(?,?,?,?)",
                         (stamp(now), p.strftime("%Y-%m-%d"), p.strftime("%Y-%m"), task))
        ident = cur.lastrowid
        db.commit()
        return ident
    except BaseException:
        db.rollback()
        raise


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(NoRedirect())


def api_page(db, task, key, body):
    ident = reserve(db, task)
    query = urllib.parse.urlencode({"key": key})
    req = urllib.request.Request(URL + "?" + query,
          data=json.dumps(body).encode(), headers={"Content-Type":"application/json"},
          method="POST")
    try:
        with OPENER.open(req, timeout=60) as response:
            data = json.load(response)
    except urllib.error.HTTPError as e:
        # Do not log request URL, headers, error body or credentials.
        if e.code in (400, 401, 403, 429):
            raise StopRun("HTTP %d: check API settings, key, quota or request" % e.code) from None
        raise RetryLater("HTTP %d" % e.code) from None
    except (OSError, ValueError):
        raise RetryLater("Network, TLS or JSON response error") from None
    if not isinstance(data, dict) or "error" in data:
        raise RetryLater("Invalid API response")
    return ident, data


def get_block(root, db, site, a, b, phase, key, pilot=False):
    sid = site_id(site)
    task = "%s:%s:%s:%s" % ("pilot" if pilot else "2027", sid, stamp(a), phase)
    body = {"period":{"startTime":stamp(a), "endTime":stamp(b)},
            "location":{"latitude":float(site["Lat"]), "longitude":float(site["Long"])},
            "extraComputations":["POLLUTANT_CONCENTRATION"],
            "universalAqi":False, "pageSize":168}
    want = expected(a, b)
    got, tokens = set(), set()
    token = None
    for _ in range(12):
        reqbody = dict(body)
        if token:
            reqbody["pageToken"] = token
        ident, data = api_page(db, task, key, reqbody)
        retrieved = stamp(utcnow())
        folder = root / ("pilot" if pilot else "archive") / sid / a.strftime("%Y%m%d")
        atomic_gzip(folder / ("%s_%012d.json.gz" % (phase, ident)),
                    {"site_id":sid,"station":site["Station"],"network":site["Network"],
                     "start":stamp(a),"end":stamp(b),"retrieved_utc":retrieved,
                     "call_id":ident,"phase":phase,"request":reqbody,"response":data})
        for h in data.get("hoursInfo", []):
            if "dateTime" in h:
                got.add(stamp(parse(h["dateTime"])))
        token = data.get("nextPageToken")
        if not token:
            break
        if token in tokens:
            raise RetryLater("Repeated page token")
        tokens.add(token)
    else:
        raise RetryLater("Pagination limit")
    # A missing pollutant does not trigger repeated paid queries; report in QC.
    missing = len(want - got)
    LOG.info("%s %s %s hours=%d/%d", site["Station"], a.date(), phase,
             len(got & want), len(want))
    return missing == 0


def init(root, source):
    sites = read_sites(source)
    dest = root / "state" / "sites.csv"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        if read_sites(dest) != sites:
            raise ValueError("Frozen station list differs. Do not alter it mid-study.")
    else:
        with open(dest, "x", newline="", encoding="utf-8") as f:
            wr = csv.DictWriter(f, fieldnames=list(sites[0]))
            wr.writeheader()
            wr.writerows(sites)
    print("Frozen stations:", len(sites))
    print("Expected site-hours:", len(sites)*8760)
    print("Nominal requests for two passes:", len(sites)*len(list(blocks()))*2)


def planned(sites, now):
    for a,b in blocks():
        if a <= now-29*DAY:
            continue
        for i,s in enumerate(sites):
            # Stagger across seven days to respect a daily cloud quota.
            for phase, delay in (("initial",1),("revision",14)):
                due = b + (delay+i%7)*DAY
                if due <= now:
                    yield (a,b,phase,s)


def run(root, db, sites, pilot=False, dry=False):
    now = utcnow()
    if pilot:
        b = (now-2*DAY).replace(minute=0, second=0, microsecond=0)
        jobs = [(b-DAY,b,"pilot",s) for s in sites[:2]]
    else:
        jobs = list(planned(sites, now))
    day = now.astimezone(PACIFIC).strftime("%Y-%m-%d")
    ready = []
    for a,b,phase,s in jobs:
        task = "%s:%s:%s:%s" % ("pilot" if pilot else "2027",site_id(s),stamp(a),phase)
        old = db.execute("SELECT last_day,tries,complete FROM tasks WHERE task=?", (task,)).fetchone()
        if old and (old[2] or old[1]>=3 or old[0]==day):
            continue
        ready.append((a,b,phase,s,task,0 if not old else old[1]))
    ready.sort(key=lambda j:(j[0],j[2]!="revision",site_id(j[3])))
    d,m = counts(db, now)
    print("Eligible tasks:", len(ready), "attempted requests today/month:", d,m, flush=True)
    if dry or not ready:
        return
    key = os.environ.get("GOOGLE_AQ_API_KEY","").strip()
    if not key:
        raise StopRun("GOOGLE_AQ_API_KEY missing")
    for a,b,phase,s,task,tries in ready:
        if a <= utcnow()-29*DAY:
            continue
        try:
            complete = get_block(root,db,s,a,b,phase,key,pilot)
        except RetryLater as e:
            LOG.warning("%s %s %s: %s",s["Station"],a.date(),phase,e)
            complete = False
        db.execute("INSERT OR REPLACE INTO tasks VALUES(?,?,?,?)",
                   (task, day, tries+1, int(complete)))
        db.commit()
    print("Requests today/month:", *counts(db,utcnow()))


def concentrations(hour):
    for pol in hour.get("pollutants", []):
        code = pol.get("code","").lower()
        c = pol.get("concentration") or {}
        v, unit = c.get("value"), c.get("units")
        if code in POLS and isinstance(v,(int,float)) and math.isfinite(v) and v>=0 and unit:
            yield code,v,unit


def export(root, sites):
    """Latest valid pollutant per site/hour; no zero fill or unit conversion."""
    out = root / "output"
    out.mkdir(exist_ok=True)
    fields = ["Network","Station","Station_Name","Station_Type_Network",
              "Station_Type_Analysis","Region","Lat","Long","datetime_utc"]
    for p in POLS:
        fields += [p,p+"_unit",p+"_retrieved_utc",p+"_phase"]
    qcfields = ["Network","Station","pollutant","expected_hours","valid_hours",
                "capture_percent","units_seen","hours_with_changed_value",
                "hours_with_initial_and_revision"]
    main_tmp = out / "hourly_2027.csv.gz.tmp"
    qc_tmp = out / "coverage_2027.csv.tmp"
    with gzip.open(main_tmp,"wt",newline="",encoding="utf-8") as f, \
         open(qc_tmp,"w",newline="",encoding="utf-8") as q:
        wr = csv.DictWriter(f,fieldnames=fields)
        qw = csv.DictWriter(q,fieldnames=qcfields)
        wr.writeheader(); qw.writeheader()
        for s in sites:
            best, first, changed, passes, units = {}, {}, set(), {}, {}
            for file in sorted((root/"archive"/site_id(s)).glob("*/*.json.gz")):
                with gzip.open(file,"rt",encoding="utf-8") as r:
                    obj=json.load(r)
                t, ident, phase = obj["retrieved_utc"],obj["call_id"],obj["phase"]
                for h in obj["response"].get("hoursInfo",[]):
                    dt = parse(h["dateTime"])
                    if not START<=dt<END or not parse(obj["start"])<=dt<parse(obj["end"]):
                        continue
                    ts=stamp(dt)
                    for p,v,u in concentrations(h):
                        k=(ts,p)
                        if k in first and first[k] != (v,u):
                            changed.add(k)
                        first.setdefault(k,(v,u))
                        passes.setdefault(k,set()).add(phase)
                        units.setdefault(p,set()).add(u)
                        rec=(t,ident,v,u,phase)
                        if k not in best or rec[:2]>best[k][:2]:
                            best[k]=rec
            valid={p:0 for p in POLS}
            for i in range(8760):
                ts=stamp(START+i*HOUR)
                row={k:s.get(k,"") for k in fields[:8]}
                row["datetime_utc"]=ts
                for p in POLS:
                    rec=best.get((ts,p))
                    if rec:
                        t,_,v,u,phase=rec
                        row.update({p:v,p+"_unit":u,p+"_retrieved_utc":t,p+"_phase":phase})
                        valid[p]+=1
                wr.writerow(row)
            for p in POLS:
                qw.writerow(dict(Network=s["Network"],Station=s["Station"],pollutant=p,
                    expected_hours=8760,valid_hours=valid[p],
                    capture_percent=round(valid[p]/87.6,3),units_seen=";".join(sorted(units.get(p,set()))),
                    hours_with_changed_value=sum(k[1]==p for k in changed),
                    hours_with_initial_and_revision=sum(k[1]==p and {"initial","revision"}<=v for k,v in passes.items())))
    os.replace(main_tmp,out/"hourly_2027.csv.gz")
    os.replace(qc_tmp,out/"coverage_2027.csv")


def selftest():
    assert len(list(blocks()))==53
    assert sum(len(expected(a,b)) for a,b in blocks())==8760
    assert len(expected(*list(blocks())[-1]))==24
    assert list(concentrations({"pollutants":[{"code":"no2","concentration":{"value":0,"units":"PARTS_PER_BILLION"}}]}))[0][1]==0
    with tempfile.TemporaryDirectory() as d:
        db=db_open(Path(d))
        t=datetime(2027,2,1,7,59,tzinfo=UTC)
        reserve(db,"a",t,daily=1,monthly=2)
        try:
            reserve(db,"b",t,daily=1,monthly=2)
            raise AssertionError("Daily cap failed")
        except StopRun:
            pass
        assert counts(db,t+2*HOUR)==(0,0)
        reserve(db,"c",t+2*HOUR,daily=2,monthly=1)
        try:
            reserve(db,"d",t+2*HOUR,daily=2,monthly=1)
            raise AssertionError("Monthly cap failed")
        except StopRun:
            pass
        db.close()
    print("Offline self-test passed")


def main():
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    parser=argparse.ArgumentParser()
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parent)
    sub=parser.add_subparsers(dest="cmd",required=True)
    p=sub.add_parser("init"); p.add_argument("--stations",type=Path,required=True)
    sub.add_parser("pilot"); sub.add_parser("run"); sub.add_parser("plan")
    sub.add_parser("status"); sub.add_parser("export"); sub.add_parser("selftest")
    args=parser.parse_args()
    if args.cmd=="selftest":
        selftest(); return
    root=args.root.resolve(); root.mkdir(parents=True,exist_ok=True)
    if args.cmd=="init":
        init(root,args.stations); return
    sites=read_sites(root/"state"/"sites.csv")
    db=db_open(root)
    try:
        if args.cmd=="export":
            export(root,sites)
        elif args.cmd=="status":
            print("Sites:",len(sites),"requests today/month:",*counts(db,utcnow()))
            print("Task states (complete, count):",db.execute("SELECT complete,count(*) FROM tasks GROUP BY complete").fetchall())
            run(root,db,sites,dry=True)
        else:
            run(root,db,sites,pilot=args.cmd=="pilot",dry=args.cmd=="plan")
    finally:
        db.close()


if __name__=="__main__":
    try:
        main()
    except StopRun as e:
        LOG.error("%s",e)
        sys.exit(2)
    except (OSError,ValueError,sqlite3.Error) as e:
        # Avoid printing raw exception messages from network operations.
        LOG.error("Local configuration, storage or data error: %s",type(e).__name__)
        sys.exit(1)
