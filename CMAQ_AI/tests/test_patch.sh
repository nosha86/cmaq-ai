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
CMAQ_AI_MODE=ORIGINAL ./test
mkdir data
CMAQ_AI_MODE=TRAIN CMAQ_AI_DATA="$WORK/data" CMAQ_AI_STRIDE=1 ./test
python "$ROOT/python/prepare.py" --out "$WORK/prepared" "$WORK/data"
python - <<'PY'
import numpy as np
x=np.load('prepared/x.npy');y=np.load('prepared/y.npy');assert x.shape==(4,13);assert np.allclose(y[:,0],.9);assert np.allclose(x[:,:3],1);print('PASS: mock patch compiled; original and training states preserved; binary extraction verified')
PY
