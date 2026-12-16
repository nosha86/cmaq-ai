#!/usr/bin/env bash
# Source from Bash: source CMAQ_AI/scripts/hx1_env.sh [build|runtime]
_cmaq_ai_hx1_env() {
    local purpose="$1" header lib incdir libdir exe deps
    case "$purpose" in build|runtime) ;; *) echo "Use build or runtime" >&2; return 2;; esac
    if ! type module >/dev/null 2>&1; then
        source /etc/profile.d/modules.sh || return 1
    fi
    export CMAQ_AI_ROOT=/gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd
    export CMAQ_AI_OPENBLAS_MODULE="${CMAQ_AI_OPENBLAS_MODULE:-OpenBLAS/0.3.23-GCC-12.3.0}"
    module load netCDF/4.9.2-iimpi-2023a || return 1
    module load netCDF-Fortran/4.6.1-iimpi-2023a || return 1
    module load "$CMAQ_AI_OPENBLAS_MODULE" || return 1
    export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
    if [[ "$purpose" == build ]]; then
        if [[ -z "${EBROOTOPENBLAS:-}" || ! -d "$EBROOTOPENBLAS" ]]; then
            echo "OpenBLAS module did not set a valid EBROOTOPENBLAS" >&2; return 1
        fi
        header=$(find -L "$EBROOTOPENBLAS" -name cblas.h -print -quit) || return 1
        lib=$(find -L "$EBROOTOPENBLAS" -name libopenblas.so -print -quit) || return 1
        if [[ -z "$header" || -z "$lib" ]]; then
            echo "Cannot locate cblas.h and libopenblas.so under $EBROOTOPENBLAS" >&2; return 1
        fi
        incdir=$(dirname "$header"); libdir=$(dirname "$lib")
        export BLAS_CFLAGS="-I$incdir"
        export BLAS_LIBS="-L$libdir -lopenblas -Wl,-rpath,$libdir"
        command -v mpiifort >/dev/null || { echo "mpiifort not found" >&2; return 1; }
        command -v g++ >/dev/null || { echo "g++ not found" >&2; return 1; }
        printf '#include <cblas.h>\n' | g++ $BLAS_CFLAGS -x c++ -E - >/dev/null || return 1
        printf 'BLAS_CFLAGS=%s\nBLAS_LIBS=%s\n' "$BLAS_CFLAGS" "$BLAS_LIBS"
    else
        exe="$CMAQ_AI_ROOT/CMAQ_AI/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
        [[ -x "$exe" ]] || { echo "Missing executable: $exe" >&2; return 1; }
        deps=$(ldd "$exe") || return 1
        if grep -q 'not found' <<< "$deps"; then
            printf '%s\n' "$deps" >&2; return 1
        fi
        command -v mpirun >/dev/null || { echo "mpirun not found" >&2; return 1; }
    fi
    echo "CMAQ-AI HX1 $purpose environment ready: $CMAQ_AI_OPENBLAS_MODULE"
}
_cmaq_ai_hx1_env "${1:-build}"
