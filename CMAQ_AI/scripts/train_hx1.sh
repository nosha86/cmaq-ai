#!/usr/bin/env bash
# Activate a PyTorch environment first; invoke with an HX1 CPU/GPU allocation.
set -euo pipefail
export PKG=/gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd/CMAQ_AI
: "${TRAIN_DATA:?set prepared training path}" "${VAL_DATA:?set prepared validation path}" "${MODEL_OUT:?set unique model output path}"
exec bash "$PKG/scripts/train_hpc.sh" "$@"
