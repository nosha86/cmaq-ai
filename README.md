# CMAQ-AI: accelerated gas-phase chemistry for CMAQ v5.4

A research implementation of a hybrid physics–AI chemical transport model for the UK CMAQ modelling system on Imperial College London's HX1 HPC. The aim is to reduce the computational cost of gas-phase chemical integration while retaining the rest of CCTM.

**Status: experimental research pilot (v0.3 HAP-enabled).** The native interface and synthetic/mock tests have passed, but the real Intel MPI build, atmospheric training, full coupled accuracy, chemical conservation and runtime improvement have not yet been demonstrated on HX1. No pretrained atmospheric model is included. Do not use this implementation for operational or regulatory reporting until validated.

## Documentation and workflow

- [HX1 installation and end-to-end user guide](docs/HX1_USER_GUIDE.md): the same complete step-by-step workflow in a separate guide.
- [Technical documentation](CMAQ_AI/README.md): input/output schema, emulator architecture, Fortran/C++ coupling, generic build instructions and limitations.
- [Test status](CMAQ_AI/TEST_STATUS.txt): completed checks and outstanding validation.

## How it works

```mermaid
flowchart TD
    A["Standard CMAQ: EBI chemistry"] --> B["TRAIN: capture converged EBI substeps"]
    B --> C["Prepare independent train / validation / test datasets"]
    C --> D["Train PyTorch residual neural network"]
    D --> E["Export model.bin"]
    E --> F["Independent offline test"]
    F --> G["SHADOW: compare against EBI, retain EBI"]
    G --> H["AI: predict complete gas substep trajectory"]
    H --> I{"Prediction passes validity checks?"}
    I -->|Yes| J["Replay native HAP degradation at every substep"]
    I -->|No| K["Run original EBI solver"]
    J --> L["Continue normal CCTM processes"]
    K --> L
```

The neural network learns the mapping from pre-chemistry species concentrations, reaction-rate constants and physical/time-step inputs to post-chemistry concentrations. Training records now represent converged EBI substeps, not the complete solver interval. Old v0.1/v0.2 records and weights must be regenerated; the revised schema fingerprint rejects old models. It does not replace WRF, MCIP, SMOKE, MEGAN, emissions, transport, deposition, clouds or aerosol modules. Aerosol concentrations can still change indirectly when gas chemistry changes.

Training uses Python/PyTorch on CPU or GPU; inference uses C++ and CBLAS within MPI-based CCTM, without requiring Python or a GPU during CCTM execution.

## Model configurations

The AI pilot now uses the full `cb6r5hap_ae7_aq` configuration, including native HAP species tables, UK DESID emissions mappings and native degradation routines. The HAP extension shares the CB6R5 gas solver; the neural network predicts gas concentrations at every nominal EBI substep. The existing `INIT_DEGRADE`, `DEGRADE` and `FINAL_DEGRADE` routines remain active wherever CMAQ enables them. Passive HAPs and aerosol species remain in the normal CMAQ processes. ISAM, DDM and integrated reaction-rate analysis are excluded from AI modes. Use the patched HAP EBI baseline with ISAM off for like-for-like comparisons.

| Mode | Behaviour |
| --- | --- |
| ORIGINAL (default) | Existing HAP/ISAM run configuration and original executable |
| BASELINE | HAP pilot executable (ISAM off), original EBI solver |
| TRAIN | HAP EBI solver (ISAM off) with paired accepted-substep extraction |
| SHADOW | AI and EBI comparison; only EBI updates the simulation |
| AI | Experimental neural-network integration, with EBI fallback for rejected cells |

## Repository layout

```text
config_cmaq.csh                 HX1 environment and pilot I/O isolation
subsys/CCTM/scripts/            CMAQ build script and model source
work/run_cctm.csh.tmplt         Parent domain (EU50)
work/run_cctm_nest1.csh.tmplt   First nest (UK10)
work/run_cctm_nest2.csh.tmplt   Second nest (UK2)
superrun.csh.tmplt              Existing nesting workflow
run.pbs_ETRS89_*.tmplt          PBS templates
CMAQ_AI/
  scripts/                     Build, patch and training launchers
  src/                         Fortran hooks and C++ inference
  python/                      Preparation, training, evaluation, timing
  tests/                       Synthetic and mock tests
  README.md                    Technical reference
  TEST_STATUS.txt              Validation status
docs/HX1_USER_GUIDE.md          Practical step-by-step guide
```

The build patches separate generated copies of `hrdriver.F` and `hrsolver.F`. It also loads current-cell photolysis rates before `INIT_DEGRADE` in every pilot mode; assess this correction against the unmodified HAP EBI build separately. It does not overwrite the production chemistry source or executable. The repository does not contain the full set of HX1 binaries, input datasets, generated build directories or trained weights.

## Step-by-step HX1 instructions

Follow sections 1–10 in sequence. Start with a short HAP EBI baseline, then collect new substep data, train and validate the model. Commands are Bash unless noted. All paths use the actual installation root; example episode dates and site-specific input/environment locations must be verified.

## 1. Obtain the source

For a new installation, only if the destination does not already exist:

```bash
mkdir -p /gpfs/shared/nosha/defra/cmaq_ai
cd /gpfs/shared/nosha/defra/cmaq_ai
git clone -b cmaq-ai-hx1 https://github.com/nosha86/cmaq-ai.git \
    v5.4.tmplt_mpi2019.8.254_amd
```

For the existing checkout, check that local work is committed or safely backed up before switching branches:

```bash
export ROOT=/gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd
cd "$ROOT"
git status
git fetch origin
git switch cmaq-ai-hx1
git pull --ff-only origin cmaq-ai-hx1
git rev-parse HEAD
export PKG="$ROOT/CMAQ_AI"
export AI_BASE=/gpfs/shared/nosha/defra/cmaq_ai
```

After a new clone, also run the export commands above. Set these three environment variables in every new shell used for the commands below. If you normally use tcsh on HX1, type `bash` before following the Bash examples. Do not mix `export` (Bash) and `setenv` (tcsh). Do not overwrite a working production directory with a clone. The branch retains the original source and adds the pilot. Some tracked work-directory symbolic links point to build directories not committed to Git; restore the required site files/binaries from the original installation rather than assuming a clone is runnable.

## 2. Build the native interface and CCTM

This is a one-time build for each source/compiler configuration. If the old pilot build directory already exists, follow section 2a before running the build command below. You do not need Python/PyTorch installed to run conventional CCTM or the native AI inference; Python 3 is required by the build patchers, and PyTorch is required to train the model.

Use an appropriate HX1 allocation and the same compiler and MPI environment as the existing CMAQ build. The repository's configuration references Intel and the existing I/O API libraries. The PBS templates load the following netCDF modules:

```bash
cd "$ROOT"
module load netCDF/4.9.2-iimpi-2023a
module load netCDF-Fortran/4.6.1-iimpi-2023a
module list
command -v mpiifort
command -v icc
command -v g++
command -v python3
command -v tcsh
command -v make
command -v mpirun

# Check the I/O API installation referenced in config_cmaq.csh:
ls -ld /gpfs/shared/nosha/defra/bin/ioapi_large/fixed_src
ls -ld /gpfs/shared/nosha/defra/bin/ioapi_large/Linux2_x86_64ifortmpi
```

Despite the historical installation directory name containing mpi2019.8.254, the current checked-in Intel configuration points to Intel MPI 2021.9.0 and the iimpi-2023a netCDF libraries. Use the actual compatible module/library combination in `config_cmaq.csh`, not the directory name as a version specification. Check that your site BLAS provides CBLAS headers and functions. The native build defaults to `-lblas`; if your BLAS uses different paths or library flags, set `BLAS_CFLAGS` and `BLAS_LIBS` to the site-specific values. Do not guess the HX1 module name or switch Fortran compiler families.

```bash
set -o pipefail
tcsh CMAQ_AI/scripts/build_hx1.csh 2>&1 | tee build_cmaq_ai.log
test -x "$PKG/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
ldd "$PKG/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
```

The script compiles `ai_hooks.o` and `libcmaq_ai.so`, generates a separate CCTM Makefile, patches its copied `hrdriver.F` and `hrsolver.F`, and links the native objects. Check the log for failures and unresolved libraries. If rebuilding, archive the existing pilot BLD directory first; the build intentionally refuses to overwrite it. Retain the original executable and build configuration. See the [technical guide](CMAQ_AI/README.md) for manual patching details.

### 2a. Upgrade from v0.2 (only if an older pilot build exists)

The old package trained on complete chemistry intervals and did not support native degradation. The v0.3 source fingerprint is intentionally incompatible. Archive the previous pilot build, rebuild with HAP, collect new training/validation/test data, and train a new model. For example, from the installation root:

```bash
OLD="$PKG/build/BLD_CCTM_v54_intel"
if [ -d "$OLD" ]; then
    mv "$OLD" "$OLD.v02.$(date +%Y%m%d%H%M%S)"
fi
tcsh CMAQ_AI/scripts/build_hx1.csh
```

Do not delete the old model or training data if needed for reproducibility; do not mix it with v0.3. Original production executables remain untouched.

### 2b. Check the build before starting a simulation

```bash
export AI_EXE="$PKG/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
ls -lh "$AI_EXE" "$PKG/build/libcmaq_ai.so"
grep -n 'CMAQ_AI_PATCH_HAP_V3' "$PKG/build/BLD_CCTM_v54_intel/"hr{driver,solver}.F
ldd "$AI_EXE" | grep -E 'cmaq_ai|mpi|netcdf|not found'
```

There should be a patch marker in both Fortran files, the executable must be present, and no dependency should report "not found". Check the shared library on an actual compute node as well. Do not invoke the bare CCTM executable without a run script: it requires CMAQ's environment and input files.

The repository includes a toy regression test under `CMAQ_AI/tests/test_patch.sh`. Run this in a separate scratch copy with a matching GNU Fortran/C++ build of the native library, not against the HX1 Intel objects. For example, in an allocated shell with GNU compilers, BLAS, NumPy and Python available:

```bash
TEST_DIR=$(mktemp -d)
mkdir "$TEST_DIR/CMAQ_AI"
cp -a "$PKG"/{scripts,src,tests,python,requirements.txt} "$TEST_DIR/CMAQ_AI/"
cd "$TEST_DIR/CMAQ_AI"
FC=gfortran CXX=g++ bash scripts/build_native.sh
bash tests/test_patch.sh
cd "$ROOT"
```

This checks the toy gas and HAP replay paths, not the actual HAP mechanism or atmospheric accuracy. Do not use the toy weights for CMAQ.

## 3. Prepare an independent pilot experiment

The AI build retains the production `cb6r5hap_ae7_aq` mechanism. All pilot modes set ISAM off. Native degradation is supported and is not disabled. The Fortran guard still rejects ISAM/DDM/IRR and special EBI debug/statistics configurations. Use consistent HAP emissions mappings and IC/BC species definitions. The pilot uses the actual HAP species tables under `subsys/CCTM/src/MECHS/cb6r5hap_ae7_aq` and defaults to the existing `work/CMAQ_Control_DESID_cb6r5hap_ae7_aq.nml` mapping.

Before running:

- Choose a short, representative episode with adequate spin-up. Use the same meteorology, emissions, grid, chemistry interval, rank count and model options for every comparison.
- Verify CB6R5HAP-compatible ICON/BCON executables, initial/boundary concentrations, species lists, namelists, emission streams, photolysis files and restart files. Use a fresh HAP-compatible initial condition or a verified matching no-ISAM HAP pilot restart; do not use a source-apportionment restart as a pilot restart. The working ICON/BCON binaries are not provided in Git.
- Use the existing UK CB6R5HAP DESID namelist (or an explicitly reviewed episode-specific replacement). Preserve the benzene, BaP and particulate-metal emission mappings; check emissions stream names and units.
- Use one independent working copy per concurrent episode/job: `superrun.csh` generates and removes scripts under `work/`. Do not run concurrent jobs sharing those paths.

Create the example pilot directory. Substitute the real input tree; never link the pilot `out` directory to production outputs.

```bash
# The existing input tree is site-specific. This is the default derived
# from config_cmaq.csh when launched from the installation root.
export SOURCE_IN="$AI_BASE/store_io/in"
# If your existing inputs are elsewhere, replace SOURCE_IN with that path.
test -d "$SOURCE_IN" || { echo "Set SOURCE_IN to the real input tree"; exit 1; }
export CMAQ_AI_IO_ROOT="$AI_BASE/store_io_hap_v03_baseline"
mkdir -p "$CMAQ_AI_IO_ROOT/out"
ln -s "$SOURCE_IN" "$CMAQ_AI_IO_ROOT/in"
export CMAQ_AI_DESID_NML="$ROOT/work/CMAQ_Control_DESID_cb6r5hap_ae7_aq.nml"
test -f "$CMAQ_AI_DESID_NML"
```

The symlink command is for a fresh root only. To prepare separate roots for the following stages, you can reuse this Bash function. It refuses to reuse an existing experiment path:

```bash
new_pilot_io() {
    local dest="$1"
    test -d "$SOURCE_IN" || return 1
    if [ -e "$dest" ] || [ -L "$dest" ]; then
        echo "Refusing to reuse $dest; choose a fresh experiment root" >&2
        return 1
    fi
    mkdir -p "$dest/out" && ln -s "$SOURCE_IN" "$dest/in"
}
```

 Check with `readlink -f` that `out` resolves to the pilot directory. If additional inputs are required outside `in`, supply them in the pilot tree following your existing configuration. Keep shared inputs read-only during simulations.

## 4. Configure the domains and submit the EBI baseline

| Domain | CCTM template | PBS template |
| --- | --- | --- |
| ETRS89_EU50 | work/run_cctm.csh.tmplt | run.pbs_ETRS89_EU50.tmplt |
| ETRS89_UK10 | work/run_cctm_nest1.csh.tmplt | run.pbs_ETRS89_UK10.tmplt |
| ETRS89_UK2 | work/run_cctm_nest2.csh.tmplt | run.pbs_ETRS89_UK2.tmplt |

Keep the existing episode-generation workflow if you already have a scheduler that renders the templates. Otherwise the following worked example renders the six top-level placeholders in `superrun.csh.tmplt` (two episode IDs, two day counts, one grid name, one domain code). The generated script creates the actual CCTM, ICON and BCON scripts, replacing their date/domain placeholders itself.

**Worked EU50 example (illustrative dates only):** use July 2025 if that episode exists in your MCIP/emission/IC/BC archive. The current superrun starts three days before the episode's first day. Here `DAYS=34` gives 28 June through 31 July inclusive, so inputs for the spin-up and adjacent episode must be present. For an initial smoke test, use a shorter compatible period (e.g. 4 days including the three-day spin-up), if the input files and boundary coverage permit. The script uses `datecalc` and `gdate2jdate.ud`; make sure these existing local utilities are on PATH.

Run from a separate episode working copy. If you are running only one job at a time, you can use the installation root; never run multiple superrun jobs in the same `work/` directory. This example uses the installation root and writes `superrun.csh`; back up any pre-existing rendered file first.

```bash
export CMAQ_AI_WORK_ROOT="$ROOT"
cd "$CMAQ_AI_WORK_ROOT"
command -v datecalc
command -v gdate2jdate.ud

EPISODE=e20250701
NEXT_EPISODE=e20250801
DAYS=34
NEXT_DAYS=34
GRID=ETRS89_EU50
DOMAIN=d01

# Verify the selected episode exists.
ls -ld "$SOURCE_IN/met/$GRID/$EPISODE"
test -f "$SOURCE_IN/met/$GRID/$EPISODE/GRIDDESC"

if [ -e superrun.csh ]; then
    cp -p superrun.csh "superrun.csh.backup.$(date +%Y%m%d%H%M%S)"
fi

sed -e "s/1111111111/$EPISODE/g" \
    -e "s/2222222222/$NEXT_EPISODE/g" \
    -e "s/3333333333/$DAYS/g" \
    -e "s/4444444444/$NEXT_DAYS/g" \
    -e "s/7777777777/$GRID/g" \
    -e "s/8888888888/$DOMAIN/g" \
    superrun.csh.tmplt > superrun.csh
chmod +x superrun.csh
grep -nE '^set (cmaq_elist|nday|gname_list|dlist)' superrun.csh
cp run.pbs_ETRS89_EU50.tmplt run_hap_eu50.pbs
```

The template has original example arrays at the top followed by the substituted arrays; the latter are the effective settings. The checked-in loop processes only the first episode per invocation (`while ($n <= 1)`). The second episode ID is needed for emissions on dates crossing the episode boundary. The grid/domain pair above runs EU50 only, not all three domains automatically. Do not submit the unrendered superrun template or substitute grid names and episode IDs blindly. Verify the generated dates and paths against your local episode inputs first.

For nested runs, render the same superrun template with the appropriate grid and domain (`ETRS89_UK10 / d02`, then `ETRS89_UK2 / d03`), and use the corresponding PBS template. Keep the same experiment I/O root and matching parent output for the nested ICON/BCON interpolation. Use a separate working directory per concurrent job, or wait for the parent job to finish successfully before re-rendering scripts in the same directory.

| Domain | MPI decomposition in CCTM template | MPI ranks |
| --- | --- | --- |
| EU50 | 8 × 8 | 64 |
| UK10 | 4 × 16 | 64 |
| UK2 | 8 × 16 | 128 |

These are repository defaults, not requirements of AI. Match PBS resources and MPI decomposition. The existing UK2 template requests two 64-CPU nodes; the EU50 and UK10 templates request one 64-CPU node. Review memory, walltime and MPI settings for the actual episode. The HAP-enabled ICON/BCON executables and their configuration files must be available in the working `work/` directory. Neither PyTorch nor the AI model is needed by ICON/BCON.

Start with the parent domain; validate its output before running the first and second nests in sequence. For an end-to-end comparison, each experiment should generate its own consistent parent boundaries and restart files. For isolated nest-only comparisons, use the same independently prepared compatible boundaries.

```bash
export CMAQ_AI_MODE=BASELINE
export CMAQ_AI_WORK_ROOT="$ROOT"  # or the absolute path of a separate rendered episode copy
# Confirm that the selected directory contains the generated superrun.csh and dependencies.
test -f "$CMAQ_AI_WORK_ROOT/superrun.csh"
qsub -V "$CMAQ_AI_WORK_ROOT/run_hap_eu50.pbs"
```

The PBS path in the example is the copy made above. For other domains/episodes, submit the corresponding prepared job file. Use `qstat -u "$USER"` to monitor the job and inspect its standard output/error and the domain logs in the experiment output tree. Check the exit status and actual output files rather than treating job completion alone as a successful simulation. Check PBS resource requests against `NPCOL * NPROW` in the rendered CCTM script. The parent template originally uses 8 x 8 MPI ranks; retain or adjust decomposition according to your actual allocation. Pass variables to compute jobs explicitly or with `qsub -V`, and check the logged mode and executable before accepting results. Use the patched HAP BASELINE with ISAM off for numerical comparison. Also compare this baseline with an unmodified no-ISAM HAP EBI build to quantify the current-cell photolysis ordering correction; do not attribute that correction to AI.

## 5. Generate paired training data

Create fresh independent pilot I/O roots using the procedure in section 3, for TRAIN, validation and held-out test periods. Use separate raw roots for each split. Example training configuration:

```bash
export CMAQ_AI_MODE=TRAIN
export CMAQ_AI_IO_ROOT="$AI_BASE/store_io_hap_v03_train"
new_pilot_io "$CMAQ_AI_IO_ROOT" || { echo "Prepare a fresh training root"; exit 1; }
export CMAQ_AI_DATA_ROOT="$AI_BASE/training_data_hap_v03/train"
export CMAQ_AI_STRIDE=1000
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
mkdir -p "$CMAQ_AI_DATA_ROOT"
qsub -V "$CMAQ_AI_WORK_ROOT/run_hap_eu50.pbs"
```

Ensure the training I/O root already contains the input tree and a fresh output directory. The template creates a unique `CMAQ_AI_DATA` directory per CCTM invocation:

```text
training_data_hap_v03/train/GRID_NAME/CTM_APPL/EXECUTION_ID/
  rank_*.schema
  rank_*.bin
```

A stride of 1000 selects approximately 0.1% of cells per chemistry call. Each selected cell writes one record for each converged EBI substep, including reduced adaptive intervals. Each record contains YC0 (pre-substep), base RKI_SAV, eight physical/time inputs (first feature is actual DTC in minutes), and YC (post-substep). The sampler is deterministic, not stratified. Do not use hourly ACONC output. The number of records and required disk space increase with the number of substeps. Use fresh v0.3 split directories; old full-interval data and weights are incompatible.

Inspect sample counts, schema, logs and disk usage. For example:

```bash
find "$CMAQ_AI_DATA_ROOT" -name 'rank_*.schema' | head
find "$CMAQ_AI_DATA_ROOT" -name 'rank_*.bin' | head
du -sh "$CMAQ_AI_DATA_ROOT"
```

Repeat with `CMAQ_AI_DATA_ROOT="$AI_BASE/training_data_hap_v03/val"` and `.../test` and different dates, re-rendering `superrun.csh` for each episode and creating a fresh I/O root for each split/experiment. Wait for the previous job to finish before changing files in a shared working directory. The driver remains in TRAIN mode for every split, since all labels must come from EBI.

A suggested research design is separate winter, spring, summer and autumn episodes, including urban/rural/marine and high ozone periods. Hold out contiguous independent days and ideally independent future-emission scenarios. The package rejects overlap in Julian dates across train, validation and test. Do not use the test set for hyperparameter selection.

## 6. Prepare the data

Activate an appropriate Python environment on HX1, with the site-compatible PyTorch CPU or CUDA build installed. Install the remaining requirements using the site-approved package workflow.

```bash
python -m pip install -r "$PKG/requirements.txt"
```

The preparation script expects **leaf directories containing rank schema files**, not the top-level raw directory. The following Bash function finds those directories recursively and passes them explicitly. Prepared output paths must be fresh.

```bash
prepare_split() {
    local split="$1"
    local raw="$AI_BASE/training_data_hap_v03/$split"
    local out="$AI_BASE/prepared_hap_v03/$split"
    local -a runs
    mapfile -d '' -t runs < <(
        find "$raw" -type f -name 'rank_*.schema' -printf '%h\0' | sort -zu
    )
    if (( ${#runs[@]} == 0 )); then
        echo "No rank schema files in $raw" >&2
        return 1
    fi
    python "$PKG/python/prepare.py" --out "$out" "${runs[@]}"
}
prepare_split train && prepare_split val && prepare_split test
```

Review each `summary.json` and `schema.json` before proceeding. All runs must use the same species ordering, reaction layout and source fingerprint. Preserve raw data until quality checks are complete.

## 7. Train and export the neural network

Within a suitable CPU or GPU allocation (not on the login node), run the following. The existing launcher is scheduler-neutral; it is not itself a PBS submission script. If submitting batch training, use your normal HX1 PBS CPU/GPU resource directives and activate your Python environment inside that job before running the commands. Exact GPU resource requests and environment paths are site-dependent and are not assumed here.

```bash
export TRAIN_DATA="$AI_BASE/prepared_hap_v03/train"
export VAL_DATA="$AI_BASE/prepared_hap_v03/val"
export MODEL_OUT="$AI_BASE/models/cb6r5hap_substep_v03"
bash "$PKG/scripts/train_hx1.sh" \
    --width 128 --blocks 2 --batch 2048 --epochs 40 --threads 4
```

The launcher chooses CPU or GPU automatically; `--device cpu` or `--device cuda` can override it. Its default thread count is 4 when SLURM_CPUS_PER_TASK is not set; on PBS pass `--threads` appropriate to the allocation. Use a new model output directory for each experiment.

Check the exported files before moving to the next stage:

```bash
ls -lh "$MODEL_OUT"
test -s "$MODEL_OUT/model.bin"
```

The initial model is a residual MLP predicting one converged EBI gas-phase substep. In inference it runs sequentially at each nominal EBI substep; all gas states must pass the guards before any HAP degradation state is changed. Hyperparameters above are a starting point, not an optimized configuration. The exported `model.bin` is the only neural-network weight file required during operational inference. Retain `weights.pt`, transform statistics, schema, configuration and training history for reproducibility.

## 8. Independent offline evaluation

```bash
export CMAQ_AI_MODEL="$MODEL_OUT/model.bin"
python "$PKG/python/evaluate.py" \
    --train "$TRAIN_DATA" --val "$VAL_DATA" \
    --test "$AI_BASE/prepared_hap_v03/test" \
    --model "$CMAQ_AI_MODEL" \
    --lib "$PKG/build/libcmaq_ai.so" \
    --out "$AI_BASE/evaluation/offline_hap_v03"
```

Review species-level bias, RMSE, MAE, log errors, change-sign agreement and acceptance coverage. Check ozone, NO/NO2, OH/HO2, nighttime radicals, HNO3, SO2, VOCs, PAN and aerosol precursors, as well as every remaining species. A high correlation alone is not evidence that the emulator reproduces chemical changes correctly.

The native inference guard rejects nonfinite, negative and out-of-range predictions. This is a heuristic, not a formal estimate of uncertainty. Exact elemental conservation is not enforced. Assess relevant chemical-family budgets and conservation using the actual mechanism and account for gas/aerosol exchanges. Do not deploy if errors, coverage or stability are unacceptable.

## 9. SHADOW mode, then AI mode

Use fresh pilot I/O roots with identical baseline dates, input files, rank count and restart conditions. Re-render the selected held-out evaluation episode first (the same episode for BASELINE, SHADOW and AI); do not accidentally compare against the training dates. If the initial BASELINE used a different episode, run BASELINE again for the held-out episode in a new I/O root, and use that root when comparing results. The examples use the function from section 3 and the EU50 PBS file from section 4.

```bash
export CMAQ_AI_MODE=SHADOW
export CMAQ_AI_IO_ROOT="$AI_BASE/store_io_hap_v03_shadow"
new_pilot_io "$CMAQ_AI_IO_ROOT" || { echo "Prepare a fresh shadow root"; exit 1; }
export CMAQ_AI_MODEL="$MODEL_OUT/model.bin"
qsub -V "$CMAQ_AI_WORK_ROOT/run_hap_eu50.pbs"
```

SHADOW predicts the complete nominal gas trajectory but uses EBI and native EBI-driven HAP degradation for the simulation. Its log metric measures final core gas concentrations, not HAP error. Compare full HAP output in actual coupled AI mode against BASELINE. Examine logs for `CMAQ_AI STEP` and compare concentrations with BASELINE; investigate unexpected differences. Only after passing offline and shadow tests:

```bash
export CMAQ_AI_MODE=AI
export CMAQ_AI_IO_ROOT="$AI_BASE/store_io_hap_v03_ai"
new_pilot_io "$CMAQ_AI_IO_ROOT" || { echo "Prepare a fresh AI root"; exit 1; }
qsub -V "$CMAQ_AI_WORK_ROOT/run_hap_eu50.pbs"
```

AI mode runs native HAP degradation using each predicted gas state; a rejected intermediate substep forces whole-cell EBI fallback before any native HAP state is changed. Oversized trajectory batches also fall back. AI does not replicate adaptive retry schedules exactly; the nominal trajectory may differ from EBI's adaptively shortened substeps and must be validated for HAP loss. Missing or incompatible model metadata is a startup error. Begin with a very short test, then one day, one week, one month and an annual run only if stability and accuracy remain acceptable. Extend to nested domains and independent future-year emissions after the parent pilot is validated. A model trained on one domain or season is not automatically valid elsewhere.

## 10. Compare results and measure speed

Use corresponding output files with identical grids and time stamps. Find actual files under `out/GRID/cctm/EPISODE`, with rank logs under `LOGS/`. For example, after choosing the evaluation episode:

```bash
find "$AI_BASE/store_io_hap_v03_baseline/out" -name 'CCTM_ACONC*' | head
find "$AI_BASE/store_io_hap_v03_ai/out" -name 'CCTM_ACONC*' | head
find "$AI_BASE/store_io_hap_v03_ai/out" -name 'CTM_LOG_*' | head
mkdir -p "$AI_BASE/evaluation"
```

Then compare a matching day (replace the paths with the actual files):

```bash
python "$PKG/python/compare_cctm.py" \
    --baseline /path/to/baseline/CCTM_ACONC_day.nc \
    --ai /path/to/ai/CCTM_ACONC_day.nc \
    --all-species \
    --all-layers --out "$AI_BASE/evaluation/coupled_hap_v03.csv"

python "$PKG/python/timing.py" /path/to/ai/LOGS/CTM_LOG_*
```

`--all-species` checks matching four-dimensional concentration inventories and rejects nonfinite fields instead of silently masking them. Verify that the output actually includes all required HAP variables. In this mechanism `BENZENE` is a core gas, `BENAPY` is gas-phase BaP, `ABENAPY` is the aerosol BaP base species, and the aerosol base species `AAS`, `ACD`, `ANI`, `APB` have modal components. Compare all existing output components and use the established post-processing to obtain benzene, total BaP, As, Cd, Ni and Pb. Also apply the existing CMAQ post-processing for PM2.5, PM10, annual NO2, MDA8 ozone, AOT40 and exceedances. Compare with EBI and independent observations. The generic script does not reconstruct PM or compliance metrics.

Report chemistry time, whole-CCTM elapsed time, core-hours, accepted/fallback fractions and memory for several matched repeat runs. Keep MPI decomposition, CPU binding, BLAS thread count and filesystem consistent. The chemistry timer covers a defined driver portion, not the full CMAQ or WRF workflow. Inference prepass and fallback can erase any potential speed gain. No speedup is guaranteed.

Overall speedup = baseline elapsed time / AI elapsed time.

## 11. Troubleshooting

| Symptom | First checks |
| --- | --- |
| Build directory already exists | Archive the old pilot build and rebuild; do not overwrite production. |
| Compiler or CBLAS error | Check Intel MPI, header paths, BLAS flags and compiler ABI; review the build log. |
| Unresolved shared library | Inspect `ldd` and module environment on the compute node. |
| Missing work namelist or binary | Restore required original site files or rebuild HAP-compatible ICON/BCON; check broken symlinks. |
| Pilot I/O root rejected | Ensure `in` and independent non-symlink `out` exist; check resolved paths. |
| DESID mapping missing | Supply the reviewed CB6R5HAP namelist using `CMAQ_AI_DESID_NML`. |
| Driver refuses ISAM, IRR or DDM | Use a scientifically appropriate supported pilot; do not bypass guards. |
| No rank records | Check TRAIN mode, data directory, sampling stride, CCTM exit status and rank logs. |
| Schema mismatch | Do not mix mechanisms/builds; regenerate compatible datasets and retrain. |
| Dates overlap | Reassign complete days to disjoint splits. |
| High EBI fallback | Review input distribution, rare regimes and range guards; improve training without weakening safeguards blindly. |
| AI is slower | Profile rank batches, BLAS threads, fallback rate and duplicated rate preparation; use EBI until a benefit is demonstrated. |

## HAP-specific validation

The mechanism-specific GC table is shared with CB6R5. The HAP NR/AE tables add further species, including gas and particle BaP and metal tracers. The native chemistry path is:

1. Load cell concentrations, meteorology, photolysis and base reaction-rate constants.
2. Initialize the native HAP degradation state using the actual current cell.
3. Generate gas trajectories in a batch before committing any cell state.
4. If every nominal substep is accepted, call native DEGRADE for each step (using the predicted gas concentrations mapped into YCCELL and the original timestep in seconds).
5. Otherwise run HRSOLVER for the entire cell. The original FINAL_DEGRADE and CGRID upload execute after either path.

The driver previously called INIT_DEGRADE before populating RJIN for the current cell. v0.3 moves it after the rate preparation in all patched modes, including BASELINE, to use the correct photolysis inputs consistently. This is a separate numerical correction from the AI emulator. The original production source/executable is not overwritten.

Validate at least BENZENE, gas/particle BaP and all metal components in the actual output, with the exact local speciation, emissions and aggregation definitions. Check OH, O3, NO3 and other oxidants relevant to degradation, and assess HAP error as a function of time, layer, season and source region. Inert pollutants can still be indirectly affected through aerosol and deposition coupling. The toy tests exercise native-degradation replay and complete fallback but do not prove atmospheric accuracy.

## 12. Validation and reproducibility checklist

- [ ] Compile the actual Intel MPI build on HX1.
- [ ] Validate HAP inputs, DESID, ICON and BCON.
- [ ] Compare patched BASELINE with an unmodified no-ISAM HAP EBI build; isolate the photolysis-ordering correction.
- [ ] Confirm TRAIN and SHADOW retain EBI concentrations.
- [ ] Confirm independent training, validation and test dates.
- [ ] Demonstrate species-level accuracy, coverage and conservation.
- [ ] Check short and long coupled simulations for drift.
- [ ] Measure total elapsed time and core-hour improvement.
- [ ] Validate nested domains, seasons and future emission scenarios.
- [ ] Record Git commit, compiler/modules, run settings, model schema, weights, data manifests and results.

Native HAP degradation is retained; ISAM acceleration remains a separate research development. The current package must not be considered a replacement for the production compliance or source-apportionment model.

See [technical documentation](CMAQ_AI/README.md) and [test status](CMAQ_AI/TEST_STATUS.txt).

## Scientific references and upstream code

- [US EPA CMAQ v5.4 source](https://github.com/USEPA/CMAQ/tree/5.4)
- [WRF-Chem AI photochemistry preprint (2024)](https://doi.org/10.22541/essoar.172656682.23681735/v1)
- [Deep Learning Emulator Towards Both Forward and Adjoint Modes of Atmospheric Gas-Phase Chemical Process (2025)](https://doi.org/10.3390/atmos16091109)

Retain the original CMAQ source notices and applicable upstream licensing provisions. The AI implementation is a research extension, not an official EPA CMAQ release.
