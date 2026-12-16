#!/usr/bin/env python3
"""Merge MPI shards to disk-backed arrays, never load whole simulation in RAM."""
import argparse,json,pathlib
import numpy as np

def schema(path):
 a=path.read_text().splitlines();ns,nr,extra=map(int,a[1].split());names=a[2:]
 if len(a[0])!=64 or len(names)!=ns or len(set(names))!=ns or extra!=8:raise ValueError(f'Bad schema {path}')
 return dict(signature=a[0],ns=ns,nr=nr,nx=ns+nr+extra,names=names,extras=['SUBSTEP_DTC_min','EBI_TMSTEP_min','N_EBI_STEPS','TEMP_K','DENSITY','ATMPRES_atm','H2O','SEAWATER'])

def main():
 p=argparse.ArgumentParser();p.add_argument('--out',required=True,type=pathlib.Path);p.add_argument('runs',nargs='+',type=pathlib.Path);p.add_argument('--chunk',type=int,default=32768);p.add_argument('--endian',choices=['little','big'],default='little');a=p.parse_args()
 files=[];sc=None;total=0; e='<' if a.endian=='little' else '>'
 for run in a.runs:
  ss=sorted(run.glob('rank_*.schema'))
  if not ss:raise ValueError(f'No schema files in {run}')
  for f in ss:
   s=schema(f)
   if sc is None:sc=s; dt=np.dtype([('meta',e+'i4',(5,)),('x',e+'f8',(s['nx'],)),('y',e+'f8',(s['ns'],))])
   if sc!=s:raise ValueError(f'Schema mismatch {f}')
   b=f.with_suffix('.bin'); size=b.stat().st_size
   if size%dt.itemsize:raise ValueError(f'Partial record {b}')
   n=size//dt.itemsize;files.append((b,n));total+=n
 if total==0:raise ValueError('No sampled records')
 a.out.mkdir(parents=True,exist_ok=False)
 X=np.lib.format.open_memmap(a.out/'x.npy',mode='w+',dtype='float32',shape=(total,sc['nx']))
 Y=np.lib.format.open_memmap(a.out/'y.npy',mode='w+',dtype='float32',shape=(total,sc['ns']))
 M=np.lib.format.open_memmap(a.out/'meta.npy',mode='w+',dtype='int32',shape=(total,5))
 pos=0;days=set()
 for f,n in files:
  if not n:continue
  arr=np.memmap(f,dtype=dt,mode='r',shape=(n,))
  for k in range(0,n,a.chunk):
   block=arr[k:k+a.chunk];x=block['x'].astype('f4');y=block['y'].astype('f4');m=block['meta']
   if not(np.isfinite(x).all() and np.isfinite(y).all()) or np.any(x[:,:sc['ns']]<0) or np.any(y<0):raise ValueError(f'Nonfinite/negative records {f} at {k}')
   z=len(block);X[pos:pos+z]=x;Y[pos:pos+z]=y;M[pos:pos+z]=m;pos+=z;days.update(map(int,np.unique(m[:,0])))
  del arr
 for v in X,Y,M:v.flush()
 (a.out/'schema.json').write_text(json.dumps(sc,indent=2));(a.out/'summary.json').write_text(json.dumps(dict(samples=total,dates=sorted(days),files=len(files)),indent=2));print(total,'samples',sorted(days))
if __name__=='__main__':main()
