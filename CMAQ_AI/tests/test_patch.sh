#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
WORK=$(mktemp -d); trap 'rm -rf "$WORK"' EXIT
cp "$ROOT/tests/fixture_driver.F" "$WORK/hrdriver.F"
cp "$ROOT/tests/hrsolver.F" "$WORK/"
python "$ROOT/scripts/patch_cmaq.py" "$WORK/hrdriver.F" --apply
cd "$WORK"
gfortran -c "$ROOT/tests/mock_state.f90"
gfortran -cpp -ffixed-line-length-none -c hrdriver.F hrsolver.F
gfortran mock_state.o hrdriver.o hrsolver.o "$ROOT/build/ai_hooks.o" -L"$ROOT/build" -lcmaq_ai -Wl,-rpath,"$ROOT/build" -o test
MOCK_EXPECT_SOLVES=4 CMAQ_AI_MODE=ORIGINAL ./test
mkdir data
MOCK_EXPECT_SOLVES=4 CMAQ_AI_MODE=TRAIN CMAQ_AI_DATA="$WORK/data" CMAQ_AI_STRIDE=1 ./test
python "$ROOT/python/prepare.py" --out "$WORK/prepared" "$WORK/data"
python - <<'PY'
import numpy as np,struct,pathlib
x=np.load('prepared/x.npy');y=np.load('prepared/y.npy')
assert x.shape==(8,13)
assert np.allclose(x[::2,0],1) and np.allclose(x[1::2,0],.9)
assert np.allclose(y[::2,0],.9) and np.allclose(y[1::2,0],.81)
assert np.allclose(x[:,5],1)
sig=pathlib.Path('data/rank_00000000.schema').read_text().splitlines()[0]; ns,nx=3,13
# Analytic mock weights, NOT trained atmospheric models.
for name,cutoff in [('accept',0.1),('reject_second',.95)]:
 scale=np.full(nx,1e-6,dtype='<f4');mean=np.zeros(nx,dtype='<f4');sd=np.ones(nx,dtype='<f4');lo=np.full(nx,-30,dtype='<f4');hi=np.full(nx,30,dtype='<f4');lo[0]=np.arcsinh(cutoff/scale[0])
 if name=='reject_second':hi[0]=np.arcsinh(1.1/scale[0])
 with open(name+'.bin','wb') as f:
  f.write(b'CMAQAI01');f.write(struct.pack('<4i',ns,nx,1,0));f.write(sig.encode());f.write(b''.join(n.ljust(16,b' ') for n in (b'NO',b'NO2',b'O3')))
  for v in (scale,mean,sd,lo,hi,np.ones(ns),np.full(ns,30),np.zeros(nx),np.zeros(1),np.zeros(ns),np.array([np.log(.9),0,0])): f.write(np.asarray(v,dtype='<f4').tobytes())
print('PASS: accepted substep extraction')
PY
MOCK_EXPECT_SOLVES=0 CMAQ_AI_MODE=AI CMAQ_AI_MODEL="$WORK/accept.bin" ./test
MOCK_EXPECT_SOLVES=4 CMAQ_AI_MODE=SHADOW CMAQ_AI_MODEL="$WORK/accept.bin" ./test
MOCK_EXPECT_SOLVES=4 CMAQ_AI_MODE=AI CMAQ_AI_MODEL="$WORK/reject_second.bin" ./test
echo "PASS: native degradation replay and whole-cell fallback"
