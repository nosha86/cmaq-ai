#!/usr/bin/env python3
"""Summarise patched CHEM timings by rank/log and date/time; wall estimate = max rank per call."""
import argparse,re,collections,json
p=argparse.ArgumentParser();p.add_argument('logs',nargs='+');a=p.parse_args();d=collections.defaultdict(list)
for f in a.logs:
 seen=set()
 for line in open(f,errors='replace'):
  if 'CMAQ_AI STEP' not in line:continue
  m=re.search(r'CMAQ_AI STEP\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(\S+)',line)
  if not m:continue
  jd,jt,ok,n=map(int,m.groups()[:4]);key=(jd,jt)
  if key in seen:raise ValueError(f'Duplicate call in {f} {key}; supply one run per rank')
  seen.add(key);err,t=map(lambda x:float(x.replace('D','E')),m.groups()[4:]);d[key].append((ok,n,err,t))
if not d:raise SystemExit('No AI step records')
if len(set(map(len,d.values())))!=1:raise SystemExit('Incomplete rank logs')
n=sum(v[1] for vals in d.values() for v in vals);ok=sum(v[0] for vals in d.values() for v in vals)
print(json.dumps(dict(steps=len(d),ranks_per_step=len(next(iter(d.values()))),accepted=ok,total=n,coverage=ok/n if n else None,approx_chem_wall_seconds=sum(max(v[3] for v in vals) for vals in d.values()),note='Layer prepass + cell integration only; compare CCTM full wall separately.'),indent=2))
