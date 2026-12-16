#!/usr/bin/env python3
"""Independent test set, native C++ predictions, guard coverage and per-species metrics."""
import argparse,ctypes as C,csv,json,pathlib,time
import numpy as np
from train import dataset,splits

def native(lib,model,sc):
 l=C.CDLL(str(pathlib.Path(lib).resolve())); l.cmaq_ai_load.argtypes=[C.c_char_p,C.c_char_p,C.c_char_p,C.c_int,C.c_int];l.cmaq_ai_load.restype=C.c_int
 ns,nx=sc['ns'],sc['nx']; names=b''.join(n.encode('ascii').ljust(16,b' ') for n in sc['names']);assert l.cmaq_ai_load(str(pathlib.Path(model).resolve()).encode(),sc['signature'].encode(),names,ns,nx)==0,'Model rejected'
 d=np.ctypeslib.ndpointer(dtype=np.float64,flags='C_CONTIGUOUS');i=np.ctypeslib.ndpointer(dtype=np.int32,flags='C_CONTIGUOUS');l.cmaq_ai_predict.argtypes=[C.c_int,C.c_int,C.c_int,d,d,i];l.cmaq_ai_predict.restype=None
 def predict(x):
  x=np.ascontiguousarray(x,dtype='f8');y=np.empty((len(x),ns),dtype='f8');ok=np.empty(len(x),dtype='i4');l.cmaq_ai_predict(nx,ns,len(x),x,y,ok);return y,ok.astype(bool)
 return predict

def main():
 p=argparse.ArgumentParser();p.add_argument('--train',required=True);p.add_argument('--val',required=True);p.add_argument('--test',required=True);p.add_argument('--model',required=True);p.add_argument('--lib',required=True);p.add_argument('--out',required=True,type=pathlib.Path);p.add_argument('--batch',type=int,default=4096);a=p.parse_args();tr,va,te=map(dataset,[a.train,a.val,a.test]);splits(tr,va,te);x,y,sc,_=te;pred=native(a.lib,a.model,sc);ns=sc['ns'];a.out.mkdir(parents=True,exist_ok=False)
 n=0;tot=0;elapsed=0.;s=np.zeros((10,ns));n_delta=np.zeros(ns)
 for k in range(0,len(x),a.batch):
  u=x[k:k+a.batch];v=y[k:k+a.batch].astype('f8');t=time.perf_counter();z,ok=pred(u);elapsed+=time.perf_counter()-t;tot+=len(u);n+=ok.sum();u=u[ok,:ns];v=v[ok];z=z[ok];e=z-v;dv=v-u;dp=z-u
  s+=np.stack([v.sum(0),z.sum(0),(v*v).sum(0),(z*z).sum(0),(v*z).sum(0),(e*e).sum(0),np.abs(e).sum(0),np.abs(dv).sum(0),((np.log10(np.maximum(z,1e-30))-np.log10(np.maximum(v,1e-30)))**2).sum(0),((np.sign(dp)==np.sign(dv))&(np.abs(dv)>1e-20)).sum(0)]);n_delta+=(np.abs(dv)>1e-20).sum(0)
 def div(a,b):return np.divide(a,b,out=np.full_like(a,np.nan,dtype='f8'),where=b>0)
 if n:
  corr=div(s[4]-s[0]*s[1]/n,np.sqrt(np.maximum(0,s[2]-s[0]**2/n)*np.maximum(0,s[3]-s[1]**2/n)));vals=np.stack([corr**2,np.sqrt(s[5]/n),s[6]/n,100*div(s[1]-s[0],s[0]),div(s[6],s[7]),np.sqrt(s[8]/n),div(s[9],n_delta)],axis=1)
 else:vals=np.full((ns,7),np.nan)
 with open(a.out/'species.csv','w') as f:
  w=csv.writer(f);w.writerow(['species','r_squared_corr','rmse_native','mae_native','nmb_pct','mae_over_mean_abs_true_change','log10_rmse','delta_sign_agreement']);w.writerows([[name,*row] for name,row in zip(sc['names'],vals)])
 report=dict(test_samples=tot,accepted=int(n),coverage=float(n/tot),native_seconds=elapsed,note='Metrics on accepted rows ONLY. Rejected rows require original EBI; this is not a coupled speed benchmark.');(a.out/'summary.json').write_text(json.dumps(report,indent=2));print(report)
if __name__=='__main__':main()
