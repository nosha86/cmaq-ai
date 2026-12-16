#!/bin/tcsh -f
# Run from the project parent, or from any location.
set root = /gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd
exec python3 "$root/CMAQ_AI/scripts/prepare_monthly.py" $argv:q
