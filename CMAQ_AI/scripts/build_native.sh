#!/usr/bin/env bash
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
OUT=${1:-"$ROOT/build"}; mkdir -p "$OUT"; OUT=$(cd "$OUT" && pwd)
# Shell splitting is intentional for user-specified flags. No fast-math: finite guards matter.
${CXX:-g++} -O3 -std=c++17 -fPIC -shared ${BLAS_CFLAGS:-} "$ROOT/src/inference.cpp" ${BLAS_LIBS:--lblas} -o "$OUT/libcmaq_ai.so"
(cd "$OUT"; ${FC:-gfortran} ${FFLAGS:--O2} -c "$ROOT/src/ai_hooks.f90" -o ai_hooks.o)
echo "Add these to the existing final CCTM link command: $OUT/ai_hooks.o -L$OUT -lcmaq_ai -Wl,-rpath,$OUT"
