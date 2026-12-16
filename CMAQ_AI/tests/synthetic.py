#!/usr/bin/env python3
"""Synthetic plumbing test only, not atmospheric chemistry."""
import pathlib,sys,subprocess,os,shutil
import numpy as np
root=pathlib.Path(__file__).resolve().parents[1]; work=pathlib.Path(sys.argv[1]).resolve();work.mkdir(parents=True,exist_ok=False)
py=sys.executable;rng=np.random.default_rng(42);ns,nr=3,2;nx=ns+nr+8;sig='a'*64
for split,day,n in [('train',2025001,10000),('val',2025002,2000),('test',2025003,2000)]:
 d=work/split;d.mkdir();(d/'rank_00000000.schema').write_text(f'{sig}\n3 2 8\nNO\nNO2\nO3\n');x=rng.uniform(.2,2,(n,nx));y=x[:,:ns].copy();change=.08*x[:,3]*x[:,0];y[:,0]-=change;y[:,1]+=change;y[:,2]*=.99;dt=np.dtype([('meta','<i4',(5,)),('x','<f8',(nx,)),('y','<f8',(ns,))]);z=np.zeros(n,dtype=dt);z['meta'][:,0]=day;z['x']=x;z['y']=y;z.tofile(d/'rank_00000000.bin');subprocess.run([py,str(root/'python/prepare.py'),'--out',str(work/(split+'_np')),str(d)],check=True)
subprocess.run([py,str(root/'python/train.py'),'--train',str(work/'train_np'),'--val',str(work/'val_np'),'--out',str(work/'model'),'--epochs','8','--width','32','--blocks','1','--batch','256','--threads','2'],check=True)
subprocess.run([py,str(root/'python/evaluate.py'),'--train',str(work/'train_np'),'--val',str(work/'val_np'),'--test',str(work/'test_np'),'--model',str(work/'model/model.bin'),'--lib',str(root/'build/libcmaq_ai.so'),'--out',str(work/'eval')],check=True)
sys.path.insert(0,str(root/'python'));from evaluate import native;from train import dataset;from model import ChemNet;import torch
x,y,sc,_=dataset(work/'test_np');pred=native(root/'build/libcmaq_ai.so',work/'model/model.bin',sc);u=np.array(x[:100]);v,ok=pred(u);st=np.load(work/'model/transforms.npz');net=ChemNet(nx,ns,32,1);net.load_state_dict(torch.load(work/'model/weights.pt',weights_only=True));net.eval()
with torch.no_grad():z=np.arcsinh(u/st['scale']);p=net(torch.tensor((z-st['mean'])/st['sd'])).numpy();expected=np.sinh(np.maximum(0,z[:,:ns]+p*st['delta']))*st['scale'][:ns]
assert ok.any();np.testing.assert_allclose(v[ok],expected[ok],rtol=3e-5,atol=1e-6);u[0,0]=1e12;u[1,0]=np.nan;_,bad=pred(u);assert not bad[0] and not bad[1];print('PASS: native/PyTorch parity, OOD/NaN fallback')
