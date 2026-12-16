# CMAQ-AI for HX1 (v0.3 HAP-preserving research pilot)

For the current repository-specific workflow, start with the [HX1 user guide](../docs/HX1_USER_GUIDE.md) and [repository README](../README.md). The generic installation commands below are retained as a technical reference; use the HX1 guide for this repository.

This package targets the uploaded CMAQ v5.4 CB6R5HAP EBI driver and Intel MPI workflow. HAP remains enabled in all pilot modes, with native degradation preserved. ISAM, DDM and integrated reaction-rate analysis remain unsupported. Actual HX1 compilation, atmospheric training, scientific validation and speedup remain unverified.

## HX1 setup

```bash
cd /gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd
# Use the exact OpenBLAS module from your successful build, if different.
export CMAQ_AI_OPENBLAS_MODULE=OpenBLAS/0.3.23-GCC-12.3.0
source CMAQ_AI/scripts/hx1_env.sh build
tcsh CMAQ_AI/scripts/build_hx1.csh
```

If compiled successfully, skip the build and use `source CMAQ_AI/scripts/hx1_env.sh runtime`. The full CCTM executable supports BASELINE, TRAIN, SHADOW and AI. No separate native CCTM build is required to begin training. Follow the [HX1 user guide](../docs/HX1_USER_GUIDE.md) for module details, ICON/BCON and PBS submission.

The AI build uses a separate `CMAQ_AI/build/BLD_CCTM_v54_intel` directory. It calls BLDMAKE in makefile-only mode, patches the generated copies of `hrdriver.F` and `hrsolver.F`, adds native objects to the exact BLDMAKE final link rule, and compiles. It does not overwrite the original executable or the upstream solver. The original run mode remains unchanged. Clone checkout excludes binaries and some symlink targets; existing HX1 prerequisites (input datasets, compiled ICON/BCON tools, library modules, namelists and symlink destinations) must be checked. The build must be run in the specified installation root; templates may be copied into monthly working directories as before. `CMAQ_AI_ROOT` always points to the source/model installation, not the working copy.

## First pilot

For HX1, use the repository's 0prep_cmaq.csh automation rather than manually exporting a mode or rendering individual templates. See the [monthly workflow](../docs/HX1_USER_GUIDE.md). The generated PBS file sources episode_env.sh, which sets the experiment, mode, raw-data root and model (if needed). The following environment settings are technical reference for manual integration only.

Use a separate CMAQ experiment directory and a separate `CMAQ_AI_IO_ROOT`, containing the same input tree (e.g. an `in` symlink to your original input directory) and an independent `out` directory. Parent and nest output paths and RUNID stay as before so boundary nesting can work within one experiment. Existing output must never be shared with a production run. If using superrun, set `CMAQ_AI_MODE`, `CMAQ_AI_IO_ROOT`, and `CMAQ_AI_DATA_ROOT` in the job environment before superrun, so config and IC/BC scripts see the same data root. Use `qsub -V` (or explicitly export the settings in your PBS script). The three domain PBS templates now default to the specified installation root, and accept `CMAQ_AI_WORK_ROOT` for independent rendered episode copies. Existing ICON/BCON executables and namelists must support the HAP pilot (ISAM off); validate boundary and restart species consistency first. Use fresh HAP-compatible initial conditions or a verified matching no-ISAM pilot restart. Set new start and fresh pilot boundary and initial conditions. Use the patched HAP EBI pilot with ISAM off as reference.

```tcsh
setenv CMAQ_AI_MODE TRAIN
setenv CMAQ_AI_IO_ROOT /gpfs/shared/nosha/defra/cmaq_ai/store_io_pilot_train
setenv CMAQ_AI_DATA_ROOT /gpfs/shared/nosha/defra/cmaq_ai/training_data
setenv CMAQ_AI_STRIDE 1000
# Example candidate from the repository; verify emission stream names and mappings first:
setenv CMAQ_AI_DESID_NML /gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd/work/CMAQ_Control_DESID_cb6r5hap_ae7_aq.nml
```

`TRAIN` uses original EBI and writes independent rank shards under `CMAQ_AI_DATA_ROOT/GRID_NAME/CTM_APPL/EXECUTION_ID/`; no Python is invoked during CCTM. Train, validation and test runs should cover disjoint days, with separate roots and all relevant seasons/domains. The original default (`ORIGINAL`) preserves your HAP/ISAM settings. `BASELINE` uses the HAP AI-patched executable but runs EBI; `SHADOW` compares AI to EBI and returns EBI; `AI` uses predictions only if model schema and range checks pass. `BASELINE` is translated to `ORIGINAL` for the driver only during MPI invocation, and restored afterwards. The pilot is an explicit opt-in. The pilot references the GC/AE/NR/CSQY and photolysis input files directly from `subsys` instead of the existing work symlinks into the omitted ISAM build. The existing UK HAP DESID mapping is the default; use an explicit reviewed override only when necessary. If you use a shared `in` tree, keep it read-only and never use a symlink for `out`. Verify the existing ICON/BCON executables and their configuration support the HAP mechanism before running nesting. See detailed training commands below (generic build details are retained for technical reference; use the HX1 build commands above, not the manual generic build paths).

## Technical reference (v0.3)

The CB6R5HAP configuration uses the same internal CB6R5 gas mechanism and adds NR/AE species. The neural network predicts only core gas integration; HAP degradation remains native. Real input data, compiled HX1 binaries, and trained atmospheric weights are not supplied.

## Architecture and operating modes

The patched HRSOLVER records `YC0` immediately before a converged numerical substep and `YC` immediately after convergence, base `RKI_SAV`, and eight physical/time features. The first time feature is actual `DTC` in minutes, including adaptive reductions; the second is nominal `EBI_TMSTEP`, and the third is `N_EBI_STEPS`. Inference batches over a horizontal layer and iterates the model at nominal substeps, retaining the complete gas trajectory. Only if every substep passes the range and finite checks is the cell committed to the AI path. The native `INIT_DEGRADE`, `DEGRADE` and `FINAL_DEGRADE` routines then execute, using predicted species mapped into YCCELL at each substep. Failed or oversized trajectories use original EBI for the entire cell before native HAP state is changed. Passive and aerosol HAPs continue through normal CCTM processing. Native CGRID conversions and units are retained. The schema fingerprint checks the source and feature layout against the trained model.

The emulator is a compact multi-output residual MLP trained in PyTorch, using a signed asinh transform of inputs and a scaled residual in concentration-transform space. It exports plain float32 weights to C++/CBLAS, with float64 data crossing the Fortran/C++ boundary. This is an intentional CPU-first design for HX1 MPI jobs, not an implementation of the paper's attention network or a GPU runtime. Training can use CUDA. Inference runs in batches over each rank's horizontal layer for each nominal substep (internally chunked at 1024); one model per rank, no Python or LibTorch in the simulation. The conservative initial implementation repeats rate preparation in the normal driver loop after the AI prepass. That has overhead; a measured performance result is necessary before optimizing it away.

`CMAQ_AI_MODE` is a new environment variable (not an EPA option):

* BASELINE: uses the patched executable with EBI, HAP and lightweight timing. The templates translate BASELINE to ORIGINAL internally; at template level ORIGINAL selects production CCTM.
* TRAIN: runs EBI and extracts deterministically sampled pairs. Requires a new directory for each executable invocation.
* SHADOW: predicts with AI but always uses EBI for concentration updates; logs accepted predictions and sum of squared log10 concentration errors (over accepted cells and all mechanism species).
* AI: replaces EBI only for accepted predictions; invalid or out-of-range cells use EBI. A missing model or schema mismatch causes a hard startup error. This mode is experimental.

ISAM, DDM/sens, integrated reaction-rate analysis, and EBI debug/statistics builds are unsupported in TRAIN/SHADOW/AI. Native HAP degradation is supported. No exact elemental balance or formal uncertainty estimator is implemented. The nominal AI substeps do not reproduce EBI's adaptive retry schedule; HAP loss may differ as a result. The pilot moves INIT_DEGRADE after rate preparation to supply current-cell RJIN in every mode. Compare patched BASELINE to unmodified no-ISAM HAP EBI independently to characterize this correction. SHADOW always retains the native EBI trajectory, so its gas error metric does not measure HAP error; validate HAP fields in AI runs.

## Optional manual integration (not required on HX1)

Skip this section if using the HX1 build launcher. It is for developers integrating a different flattened build tree. Use the same modules, compiler, MPI, netCDF and I/O API settings as your working CMAQ v5.4 run. Keep the production executable untouched. Copy the flattened, already working `BLD_CCTM...` directory (not the top-level Git repository) into a separate pilot directory, and ensure the files are real copies, not links back to production. Set your own paths. The package assumes Linux x86-64, little endian, default 32-bit Fortran INTEGER and 64-bit REAL(8), and a CBLAS-compatible BLAS. No compiler `-ffast-math`/`-Ofast` for the inference library; avoid flags altering default integer/real widths. Original CMAQ may need its existing extended fixed-line compiler flag.

```bash
export PKG=/your/path/CMAQ_AI
export BLD=/your/path/BLD_CCTM_AI
# Use your existing environment; example only:
export FC=mpif90 CXX=g++
# If using OpenBLAS module, set appropriate include/library options:
# export BLAS_CFLAGS='-I/path/include'
# export BLAS_LIBS='-L/path/lib -lopenblas -Wl,-rpath,/path/lib'
$PKG/scripts/build_native.sh "$PKG/build"
python "$PKG/scripts/patch_cmaq.py" "$BLD/hrdriver.F" > "$BLD/ai_preview.diff"
# Inspect the diff. The script checks unique source anchors and mechanism name.
python "$PKG/scripts/patch_cmaq.py" "$BLD/hrdriver.F" --apply
python "$PKG/scripts/patch_makefile.py" "$BLD/Makefile" "$PKG/build"
python "$PKG/scripts/patch_makefile.py" "$BLD/Makefile" "$PKG/build" --apply
cd "$BLD"
make -j 8 2>&1 | tee build_ai.log
```

If the Makefile helper cannot find the exact final link recipe, edit only the executable link line (after the existing CCTM objects and libraries) and append:

```
/absolute/path/CMAQ_AI/build/ai_hooks.o -L/absolute/path/CMAQ_AI/build -lcmaq_ai -Wl,-rpath,/absolute/path/CMAQ_AI/build
```

Never replace existing MPI/I/O API/netCDF flags or add the native object to compilation-only commands. If recompiling produces no link step, remove the pilot executable and its `hrdriver.o` then rebuild. Do not rerun bldit after patching unless intentionally rebuilding the pilot from scratch; it may overwrite the source. Backups `*.cmaq_ai_original` are created by the patchers. Source fingerprint includes visible `hr*`, `rxns_*`, mechanism and selected aerosol/degradation files in the flat build. It is not a complete executable hash. Record compiler flags, run options, source revision and emissions configuration separately. The same patched chemistry source must be used for training and inference; changing the mechanism requires retraining. If the patch refuses the driver, supply the local source and Makefile for adaptation instead of forcing it.

In the repository templates use BASELINE, not ORIGINAL. BASELINE selects the AI-linked executable and runs EBI. A separate unmodified no-ISAM reference comparison is needed for scientific qualification, not for starting training. Use the same date, restart, compiler and MPI layout. Compare concentrations, aerosol fields and other diagnostics. Expect TRAIN/SHADOW to agree with patched BASELINE; compare the unmodified baseline separately because of the intentional photolysis ordering correction. Investigate differences. The run script must point to the new executable and a separate output directory. The repository supplies the site-specific templates, but not local input data or compiled ICON/BCON.

## 2. Collect paired chemical data

Example csh settings inside a COPY of the working run script (before MPI launch):

```csh
setenv CMAQ_AI_MODE TRAIN
setenv CMAQ_AI_STRIDE 1000
setenv CMAQ_AI_DATA /your/scratch/ai_data/train_20250115
mkdir -p $CMAQ_AI_DATA
setenv OMP_NUM_THREADS 1
setenv OPENBLAS_NUM_THREADS 1
setenv MKL_NUM_THREADS 1
```

Set a new `CMAQ_AI_DATA` for every CCTM process invocation, including daily restart loops. For example derive it from the existing run date variable, and include scenario/run ID if appropriate. Never reuse a directory with rank files. Sampling stride 1000 selects approximately 0.1% of cells per chemistry call and records each accepted EBI substep of each selected cell. Start with 100 for a tiny domain or 1000 for UK2; this is a uniform deterministic sample, not a stratified sampler. Include separate pollution, marine, rural, urban and high-altitude episodes, and inspect distributions; adjust sampling and collect targeted runs for rare events. Make sure the filesystem has sufficient capacity. Do not use a shared single file for MPI ranks.

For an initial scientific dataset, select separate 2025 training episodes in winter, spring, summer and autumn after adequate spin-up, then reserve different contiguous episodes for validation and testing. The test set must not be used for model selection. The split guard rejects overlapping Julian dates (YYYYDDD). Same-day alternative scenarios must remain in a single split. Training using 2025 only does not establish applicability to 2030/2035/2040. Add future scenarios to train only if they are in the intended deployment domain; retain independent scenario tests. The user should select specific dates from their actual model archive.

Each rank creates a schema text file (fingerprint, dimensions, ordered species) and raw little-endian stream records: five int32 values (date/time/global col/global row/layer), `nx` float64 input values, `ns` float64 output values. `nx=ns+nr+8`. Record size = 20+8*(nx+ns) bytes. E.g. 150 species and 350 reactions would produce ~5.28 kB/sample or ~52.8 GB for ten million samples (illustrative counts; real counts come from schema). Prepare checks exact record length and nonfinite/negative concentrations. The fingerprint cannot detect every runtime setting change; keep a run manifest. Preserve raw binary until QC is complete.

## 3. Prepare and train

Use a separate Python environment with NumPy/PyTorch, and optionally xarray/netCDF4 for coupled analysis. Install the appropriate PyTorch CPU or CUDA build for the cluster rather than assuming a CUDA version. On HX1 use your site-approved environment/modules; set actual paths below.

```bash
python -m pip install -r "$PKG/requirements.txt"
python "$PKG/python/prepare.py" --out /scratch/prepared/train /scratch/raw/train_*
python "$PKG/python/prepare.py" --out /scratch/prepared/val /scratch/raw/val_*
python "$PKG/python/prepare.py" --out /scratch/prepared/test /scratch/raw/test_*
python "$PKG/python/train.py" --train /scratch/prepared/train \
  --val /scratch/prepared/val --out /scratch/models/cb6r5_pilot \
  --device auto --width 128 --blocks 2 --batch 2048 --epochs 40 --threads 4
```

The output contains `weights.pt`, `model.bin`, transform statistics, history, configuration and exact schema. Training uses disk-backed NPY files and batches, computes normalization exclusively from training data, and stops on validation loss. The native runtime only requires `model.bin`; no synthetic demo weights are included. The default architecture/learning rate are starting points, not optimised. Explore width 64/128/256 and 0/1/2 residual blocks on validation data. Monitor memory and convergence. GPU training and CPU deployment are independent.

## 4. Independent offline evaluation

```bash
python "$PKG/python/evaluate.py" --train /scratch/prepared/train \
 --val /scratch/prepared/val --test /scratch/prepared/test \
 --model /scratch/models/cb6r5_pilot/model.bin \
 --lib "$PKG/build/libcmaq_ai.so" --out /scratch/eval/offline1
```

`species.csv` gives correlation squared, RMSE, MAE, NMB, error relative to mean absolute chemical change, log10 RMSE and change-sign agreement. Native inference is used, not just PyTorch. Report both acceptance coverage and accepted-only metrics; fallback cells are not assigned fabricated AI results. Examine distributions by layer, date, solar regime, pollution and species. R² alone is inadequate because initial and final concentrations may be similar. The guard uses per-feature training extrema in transformed space with a 2% range margin and finite/nonnegative checks, output bounds and the solver's 1000 ppm-style limit for initially lower concentrations. It is a heuristic, not an uncertainty estimator or proof of accuracy. The guard may reject most real data and require improvement, especially for near-zero radicals. Check actual coverage. No code imposes exact nitrogen/sulfur/carbon conservation; validate meaningful chemical families using the real mechanism stoichiometry (some lumped species lack simple elemental formulas, and gas-phase integration can exchange mass with aerosol-related species).

## 5. Coupled tests: SHADOW then AI

In a new copy of the usual csh run script:

```csh
setenv CMAQ_AI_MODE SHADOW
setenv CMAQ_AI_MODEL /scratch/models/cb6r5_pilot/model.bin
setenv OMP_NUM_THREADS 1
setenv OPENBLAS_NUM_THREADS 1
setenv MKL_NUM_THREADS 1
```

Keep conventional EBI results for shadow runs. Compare with the patched HAP BASELINE and confirm identical EBI concentration updates and stable integration. Inspect rank logs for `CMAQ_AI STEP`: date, time, accepted, total, squared log error sum, timed portion seconds. In SHADOW, aggregate log RMSE = sqrt(sum(error)/(sum(accepted)*ns)). Change `SHADOW` to `AI` only after independent offline and shadow quality are satisfactory. Run one step, one day, one week, one month, then full year, with identical baseline inputs, restart and MPI layout. Compare all species, not only ozone and NO2. Use `compare_cctm.py --all-species` to check the actual concentration inventory, including HAPs, and the established HAP post-processing for BENZENE, BaP, As, Cd, Ni and Pb. For UK compliance also calculate PM2.5, PM10, NO2 annual mean, MDA8, AOT40 and exceedance statistics with your existing validated post-processing; the generic comparison script does not reconstruct PM or regulatory metrics.

```bash
python "$PKG/python/compare_cctm.py" --baseline /scratch/baseline/ACONC.nc \
 --ai /scratch/hybrid/ACONC.nc --species O3 NO NO2 HNO3 SO2 --out /scratch/compare.csv
python "$PKG/python/timing.py" /scratch/hybrid/CTM_LOG_*
```

Use ordered matching daily files; quote individual paths, or shell-expand matching lists. The comparison checks grid and TFLAG and uses surface layer by default; add `--all-layers` for 3D. Use separate logs per rank. Timing is the timed chemistry driver portion (not WRF or full CHEM, excludes initial meteorology/heterogeneous setup and final aerosol update); aggregate max rank per step as an approximate wall measure. Compare full scheduler elapsed time, CCTM walltime, core-hours, memory and chemistry timers, with multiple repeated runs at fixed rank counts, CPU binding and filesystems. Report baseline, shadow overhead, AI coverage and AI timing. If AI is not faster than EBI, do not claim acceleration. Try smaller model, faster BLAS, batch layout and less duplicated setup after verifying scientific correctness. A single rank/thread per core is the default recommendation; avoid BLAS oversubscription on 64-CPU nodes.

Example acceptance targets to agree with your team before testing (not guaranteed): baseline equivalence in ORIGINAL/TRAIN/SHADOW; no negative/NaN concentrations; no persistent drift in major pollutants or radical/precursor families; high accepted coverage; meaningful end-to-end walltime savings; regulatory metrics within defined project tolerance; independent observations evaluated as well as conventional CMAQ. Do not tune on final test episodes. A successful chemistry emulator is not automatically a scientifically acceptable compliance model.

## 6. Tests and reproducibility

From package directory:

```bash
scripts/build_native.sh
OPENBLAS_NUM_THREADS=1 python tests/synthetic.py /tmp/cmaq_ai_demo_unique
bash tests/test_patch.sh
```

These test the native library and Fortran ABI, simulated binary records, independent date split, training and export, native/PyTorch numerical agreement, out-of-range and NaN fallback, converged substep capture, mock HAP replay in AI, EBI retention in SHADOW and complete fallback after a rejected intermediate prediction. They are synthetic plumbing tests only; no real CB6R5 results or trained chemistry weights are supplied. `TEST_STATUS.txt` records what was run when the package was prepared.

## References and source anchors

* EPA CMAQ public 5.4 branch: https://github.com/USEPA/CMAQ/tree/5.4
* CB6R5 EBI driver: https://github.com/USEPA/CMAQ/blob/5.4/CCTM/src/gas/ebi_cb6r5_ae7_aq/hrdriver.F
* EBI solver: https://github.com/USEPA/CMAQ/blob/5.4/CCTM/src/gas/ebi_cb6r5_ae7_aq/hrsolver.F
* Xia et al. (2024), WRF-Chem AIPC preprint: https://doi.org/10.22541/essoar.172656682.23681735/v1
* Deep Learning Emulator Towards Both Forward and Adjoint Modes of Atmospheric Gas-Phase Chemical Process (2025): https://doi.org/10.3390/atmos16091109
* Numerical GPU alternative (not AI): https://pmc.ncbi.nlm.nih.gov/articles/PMC11833868/

The supplied patcher inserts new code into the copied driver and solver and duplicates the native rate-preparation block at patch time; it does not redistribute a full EPA source tree. Retain upstream notices and follow its licensing provisions.
