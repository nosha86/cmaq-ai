#!/usr/bin/env bash
# Submit using your actual site partition/account and CPU/GPU allocation flags.
# Requires already activated Python environment and absolute paths.
set -euo pipefail
: "${PKG:?set PKG}" "${TRAIN_DATA:?set TRAIN_DATA}" "${VAL_DATA:?set VAL_DATA}" "${MODEL_OUT:?set MODEL_OUT}"
export OMP_NUM_THREADS=${SLURM_CPUS_PER_TASK:-4}
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
python "$PKG/python/train.py" --train "$TRAIN_DATA" --val "$VAL_DATA" --out "$MODEL_OUT" --threads "$OMP_NUM_THREADS" --device auto "$@"
