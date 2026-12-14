#!/usr/bin/env python3
"""Compare matching I/O API NetCDF outputs in bounded time chunks; no interpolation."""
import argparse,csv,pathlib
import numpy as np
import xarray as xr
p=argparse.ArgumentParser();p.add_argument('--baseline',nargs='+',required=True);p.add_argument('--ai',nargs='+',required=True);p.add_argument('--species',nargs='+',default=['O3','NO','NO2','HNO3','SO2']);p.add_argument('--all-species',action='store_true',help='Compare every concentration variable in matching files');p.add_argument('--out',required=True);p.add_argument('--all-layers',action='store_true');a=p.parse_args()
if len(a.baseline)!=len(a.ai):raise ValueError('Different file counts')
rows=[];keys=['NCOLS','NROWS','NLAYS','GDTYP','XORIG','YORIG','XCELL','YCELL','P_ALP','P_BET','P_GAM','XCENT','YCENT','VGTYP','VGLVLS']
for x,y in zip(a.baseline,a.ai):
 with xr.open_dataset(x,decode_times=False) as b,xr.open_dataset(y,decode_times=False) as c:
  for k in keys:
   if k not in b.attrs or k not in c.attrs or not np.array_equal(b.attrs[k],c.attrs[k]):raise ValueError(f'Grid mismatch/missing {k}: {x}, {y}')
  if 'TFLAG' not in b or 'TFLAG' not in c or not np.array_equal(b.TFLAG.values,c.TFLAG.values):raise ValueError('TFLAG mismatch')
  species=a.species
  if a.all_species:
   bv={k for k,v in b.data_vars.items() if {'TSTEP','LAY','ROW','COL'}.issubset(v.dims)}
   cv={k for k,v in c.data_vars.items() if {'TSTEP','LAY','ROW','COL'}.issubset(v.dims)}
   if bv!=cv or not bv:raise ValueError(f'Species inventory mismatch or empty: baseline-only {sorted(bv-cv)}, AI-only {sorted(cv-bv)}')
   species=sorted(bv)
  for sp in species:
   if sp not in b or sp not in c:raise ValueError(f'Missing {sp}')
   u,v=b[sp],c[sp]
   if u.dims!=v.dims or u.shape!=v.shape or u.attrs.get('units','').strip()!=v.attrs.get('units','').strip():raise ValueError(f'Dimension/unit mismatch {sp}')
   if not a.all_layers and 'LAY' in u.dims:u=u.isel(LAY=0);v=v.isel(LAY=0)
   n=0;sa=sb=ss=ma=0.;maxabs=0.
   for t in range(u.sizes.get('TSTEP',1)):
    i=u.isel(TSTEP=t) if 'TSTEP' in u.dims else u;j=v.isel(TSTEP=t) if 'TSTEP' in v.dims else v
    i=np.asarray(i,dtype='f8');j=np.asarray(j,dtype='f8')
    if not (np.isfinite(i).all() and np.isfinite(j).all()):raise ValueError(f'Nonfinite concentration {sp} at time index {t}')
    i=i.ravel();j=j.ravel();e=j-i
    if len(e):n+=len(e);sa+=i.sum();sb+=j.sum();ss+=(e*e).sum();ma+=np.abs(e).sum();maxabs=max(maxabs,np.abs(e).max())
   if not n:raise ValueError(f'No finite cells {sp}')
   rows.append([pathlib.Path(x).name,sp,n,sa/n,sb/n,100*(sb-sa)/sa if sa else np.nan,np.sqrt(ss/n),ma/n,maxabs])
with open(a.out,'w') as f:
 w=csv.writer(f);w.writerow(['baseline_file','species','n','baseline_mean','ai_mean','nmb_pct','rmse','mae','max_absolute_error']);w.writerows(rows)
