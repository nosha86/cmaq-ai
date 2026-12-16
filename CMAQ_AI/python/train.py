#!/usr/bin/env python3
import argparse,json,pathlib,random,struct
import numpy as np
import torch
from model import ChemNet

def dataset(path):
 p=pathlib.Path(path);return np.load(p/'x.npy',mmap_mode='r'),np.load(p/'y.npy',mmap_mode='r'),json.loads((p/'schema.json').read_text()),json.loads((p/'summary.json').read_text())
def splits(*ds):
 for i,a in enumerate(ds):
  for b in ds[i+1:]:
   if a[2]!=b[2]:raise ValueError('Schema mismatch')
   if set(a[3]['dates'])&set(b[3]['dates']):raise ValueError('Dates overlap across splits; use independent episodes')
def export(path,net,sc,stats):
 with open(path,'wb') as f:
  f.write(b'CMAQAI01');f.write(struct.pack('<4i',sc['ns'],sc['nx'],net.input.out_features,len(net.blocks)));f.write(sc['signature'].encode('ascii'));f.write(b''.join(n.encode('ascii').ljust(16,b' ') for n in sc['names']))
  for k in ('scale','mean','sd','lo','hi','delta','yhi'):f.write(np.asarray(stats[k],dtype='<f4').tobytes())
  for l in net.ordered_layers():
   for v in (l.weight,l.bias):f.write(v.detach().cpu().numpy().astype('<f4').tobytes())
def main():
 p=argparse.ArgumentParser();p.add_argument('--train',required=True);p.add_argument('--val',required=True);p.add_argument('--out',required=True,type=pathlib.Path);p.add_argument('--epochs',type=int,default=40);p.add_argument('--batch',type=int,default=2048);p.add_argument('--width',type=int,default=128);p.add_argument('--blocks',type=int,default=2);p.add_argument('--lr',type=float,default=.001);p.add_argument('--patience',type=int,default=8);p.add_argument('--seed',type=int,default=42);p.add_argument('--device',default='auto');p.add_argument('--stats-samples',type=int,default=100000);p.add_argument('--threads',type=int,default=4);a=p.parse_args()
 torch.set_num_threads(a.threads);torch.manual_seed(a.seed);rng=np.random.default_rng(a.seed);random.seed(a.seed)
 tr,va=dataset(a.train),dataset(a.val);splits(tr,va);x,y,sc,_=tr;ns,nx=sc['ns'],sc['nx'];a.out.mkdir(parents=True,exist_ok=False)
 # Sample only training data to determine characteristic scales; scan all training data for range/standardisation.
 ids=np.sort(rng.choice(len(x),size=min(len(x),a.stats_samples),replace=False));sample=np.abs(x[ids]).astype('f8');scale=np.empty(nx,dtype='f4')
 for j in range(nx):
  v=sample[:,j];v=v[v>1e-30];scale[j]=max(np.median(v) if len(v) else 1e-30,1e-30)
 sums=np.zeros(nx);sq=np.zeros(nx);lo=np.full(nx,np.inf);hi=-lo.copy();dsq=np.zeros(ns);yhi=np.zeros(ns)
 for i in range(0,len(x),16384):
  z=np.arcsinh(x[i:i+16384].astype('f8')/scale);t=np.arcsinh(y[i:i+16384].astype('f8')/scale[:ns]);sums+=z.sum(0);sq+=(z*z).sum(0);lo=np.minimum(lo,z.min(0));hi=np.maximum(hi,z.max(0));dsq+=((t-z[:,:ns])**2).sum(0);yhi=np.maximum(yhi,t.max(0))
 mean=sums/len(x);sd=np.maximum(np.sqrt(np.maximum(0,sq/len(x)-mean**2)),.05);delta=np.maximum(np.sqrt(dsq/len(x)),.05)
 stats={k:np.asarray(v,dtype='f4') for k,v in dict(scale=scale,mean=mean,sd=sd,lo=lo,hi=hi,delta=delta,yhi=yhi).items()}
 np.savez(a.out/'transforms.npz',**stats);(a.out/'schema.json').write_text(json.dumps(sc,indent=2));(a.out/'config.json').write_text(json.dumps(vars(a),default=str,indent=2))
 dev=torch.device(('cuda' if torch.cuda.is_available() else 'cpu') if a.device=='auto' else a.device);net=ChemNet(nx,ns,a.width,a.blocks).to(dev);opt=torch.optim.AdamW(net.parameters(),lr=a.lr);sched=torch.optim.lr_scheduler.ReduceLROnPlateau(opt,patience=3,factor=.5)
 S={k:torch.tensor(v,device=dev) for k,v in stats.items()}
 def epoch(data,training):
  xx,yy=data[:2];net.train(training);sumloss=0.;n=0
  # Shuffle large contiguous blocks and then rows within each block; bounded RAM, mostly sequential I/O.
  blocks=np.arange(0,len(xx),a.batch*16); 
  if training:rng.shuffle(blocks)
  with torch.set_grad_enabled(training):
   for start in blocks:
    stop=min(start+a.batch*16,len(xx));inds=np.arange(start,stop)
    if training:rng.shuffle(inds)
    for j in range(0,len(inds),a.batch):
     idx=inds[j:j+a.batch];u=torch.from_numpy(np.array(xx[idx])).to(dev);v=torch.from_numpy(np.array(yy[idx])).to(dev)
     z=torch.asinh(u/S['scale']);target=torch.asinh(v/S['scale'][:ns]);pred=net((z-S['mean'])/S['sd']);d=(target-z[:,:ns])/S['delta'];loss=torch.nn.functional.smooth_l1_loss(pred,d)
     if training:opt.zero_grad(set_to_none=True);loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),5.);opt.step()
     if not torch.isfinite(loss):raise RuntimeError('Nonfinite loss')
     sumloss+=loss.item()*len(idx);n+=len(idx)
  return sumloss/n
 best=float('inf');stale=0;history=[]
 for ep in range(a.epochs):
  tl=epoch(tr,True);vl=epoch(va,False);sched.step(vl);history.append(dict(epoch=ep+1,train=tl,val=vl));print(history[-1],flush=True)
  if vl<best:
   best=vl;stale=0;torch.save(net.state_dict(),a.out/'weights.pt');export(a.out/'model.bin',net,sc,stats)
  else:stale+=1
  (a.out/'history.json').write_text(json.dumps(history,indent=2))
  if stale>=a.patience:break
 print('Best validation loss',best,'; model is NOT certified until coupled evaluation')
if __name__=='__main__':main()
