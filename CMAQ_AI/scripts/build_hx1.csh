#!/bin/tcsh -f
# Run from HX1 after loading the same Intel MPI/compiler and BLAS modules as CMAQ.
setenv CMAQ_AI_ROOT /gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd
setenv CMAQ_AI_BUILD Y
setenv CMAQ_AI_MODE ORIGINAL
cd "$CMAQ_AI_ROOT"
source ./config_cmaq.csh intel
if ( $status != 0 ) exit 1
setenv FC "$myFC"
if ( ! $?CXX ) setenv CXX g++
# BLAS_CFLAGS and BLAS_LIBS can be set externally for the loaded BLAS (CBLAS required).
bash "$CMAQ_AI_ROOT/CMAQ_AI/scripts/build_native.sh" "$CMAQ_AI_ROOT/CMAQ_AI/build"
if ( $status != 0 ) exit 1
cd "$CMAQ_AI_ROOT/subsys/CCTM/scripts"
./bldit_cctm.csh intel
if ( $status != 0 ) exit 1
