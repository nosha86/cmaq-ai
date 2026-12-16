# CMAQ-AI: accelerated gas-phase chemistry for CMAQ v5.4

A research implementation of a hybrid physics–AI chemical transport model for the UK CMAQ modelling system on Imperial College London's HX1 HPC. The aim is to reduce the computational cost of gas-phase chemical integration while retaining the rest of CCTM.

**Status: experimental research pilot (v0.3 HAP-enabled).** The native interface and synthetic/mock tests have passed. HX1 Intel MPI compilation was reported successful by the repository user on 15 December 2026; atmospheric training, coupled accuracy, conservation and runtime improvement still require validation. No pretrained atmospheric model is included. Do not use this implementation for operational or regulatory reporting until validated.

## Documentation and workflow

- [HX1 installation and end-to-end user guide](docs/HX1_USER_GUIDE.md): monthly preparation, submission, training and evaluation instructions using 0prep_cmaq.csh.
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

The neural network learns the mapping from pre-chemistry species concentrations, reaction-rate constants and physical/time-step inputs to post-chemistry concentrations. Training records represent converged EBI substeps; the schema fingerprint checks that the trained model matches the chemistry implementation. It does not replace WRF, MCIP, SMOKE, MEGAN, emissions, transport, deposition, clouds or aerosol modules. Aerosol concentrations can still change indirectly when gas chemistry changes.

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
0prep_cmaq.csh                  Monthly preparation entry point
config_cmaq.csh                 HX1 environment and pilot I/O isolation
subsys/CCTM/scripts/            CMAQ build script and model source
work/run_cctm.csh.tmplt         Parent domain (EU50)
work/run_cctm_nest1.csh.tmplt   First nest (UK10)
work/run_cctm_nest2.csh.tmplt   Second nest (UK2)
superrun.csh.tmplt              Existing nesting workflow
run.pbs_ETRS89_*.tmplt          PBS templates
CMAQ_AI/
  scripts/                     Build, HX1 environment, monthly preparation and training launchers
  src/                         Fortran hooks and C++ inference
  python/                      Preparation, training, evaluation, timing
  tests/                       Synthetic and mock tests
  README.md                    Technical reference
  TEST_STATUS.txt              Validation status
docs/HX1_USER_GUIDE.md          Practical step-by-step guide
```

The build patches separate generated copies of `hrdriver.F` and `hrsolver.F`. It also loads current-cell photolysis rates before `INIT_DEGRADE` in every pilot mode; assess this correction against the unmodified HAP EBI build separately. It does not overwrite the production chemistry source or executable. The repository does not contain the full set of HX1 binaries, input datasets, generated build directories or trained weights.

## Step-by-step monthly workflow on HX1

The current HAP-enabled CMAQ v5.4 pilot uses the same monthly workflow as your conventional CMAQ jobs:

```text
0prep_cmaq.csh
    -> monthly working directories
    -> superrun.csh and d01/d02/d03.<month>.pbs
    -> run_ETRS89_EU50.sh / run_ETRS89_UK10.sh / run_ETRS89_UK2.sh
    -> qsub
    -> superrun.csh generates ICON, BCON and CCTM scripts
```

The only differences are the executable (shared AI-linked CCTM), the selected mode, separate output directories, OpenBLAS and training-data extraction. HAP is retained and ISAM is off. No Python is used by CCTM itself. A Python standard-library helper prepares the monthly scripts. PyTorch is required only for training/evaluating the neural network.

**Already compiled CMAQ-AI? Skip the build in step 2. Do not compile a second CCTM to start BASELINE or TRAIN.**

## 1. Update the repository

From Bash on HX1 (type bash first if your shell is tcsh):

```bash
cd /gpfs/shared/nosha/defra/cmaq_ai
export BASE="$PWD"
export TMPL="$BASE/v5.4.tmplt_mpi2019.8.254_amd"
export PKG="$TMPL/CMAQ_AI"
cd "$TMPL"
git status
git fetch origin
git switch cmaq-ai-hx1
git pull --ff-only origin cmaq-ai-hx1
cd "$BASE"
```

For a new installation only, clone the branch into the specified TMPL directory instead. Do not overwrite an existing source or simulation directory. Set BASE, TMPL and PKG as above in each new Bash shell.

The new 0prep_cmaq.csh is inside the GitHub checkout. You can invoke it from the project parent using its full path, as shown below. There is no need to overwrite your existing 0prep_cmaq.csh in the parent directory.

## 2. Load modules and build (one time only)

```bash
cd "$TMPL"
module load netCDF/4.9.2-iimpi-2023a
module load netCDF-Fortran/4.6.1-iimpi-2023a
module load OpenBLAS/0.3.23-GCC-12.3.0
export CMAQ_AI_OPENBLAS_MODULE=OpenBLAS/0.3.23-GCC-12.3.0
source "$PKG/scripts/hx1_env.sh" build
```

The helper loads these modules, locates cblas.h and libopenblas.so, exports BLAS_CFLAGS and BLAS_LIBS and limits BLAS/OpenMP to one thread per MPI rank. Use the exact OpenBLAS module from your successful build if different. The Intel MPI/Fortran compiler and I/O API configuration is taken from config_cmaq.csh.

Run the following only if the executable is not already successfully compiled:

```bash
cd "$TMPL"
set -o pipefail
tcsh CMAQ_AI/scripts/build_hx1.csh 2>&1 | tee build_cmaq_ai.log
```

Check the existing executable:

```bash
source "$PKG/scripts/hx1_env.sh" runtime
ls -lh "$PKG/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
ldd "$PKG/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
cd "$BASE"
```

No shared dependency should be marked "not found". This is the complete CCTM executable, including the original EBI solver and HAP. BASELINE and TRAIN need no weights; SHADOW and AI need model.bin. Do not link the production ISAM CCTM executable into pilot working directories.

## 3. Tell the preparation script where the existing inputs and ICON/BCON are

By default, the new preparation script uses:

| Item | Default path |
| --- | --- |
| Input tree | $BASE/store_io/in |
| Existing site monthly directories | $BASE/v5.4_ETRS89_<grid>_mpi2019.8.254.<month>/work |
| Fallback site files | $TMPL/work |
| Shared AI executable | $PKG/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe |

It looks for existing working monthly directories, including the corresponding domain and month number in your original naming convention. It copies usable input/configuration files and HAP-compatible ICON_v54.exe, BCON_v54.exe and their .cfg files, then copies the current run templates, DESID and other required namelists from the GitHub checkout. It does not copy the large source/build tree or the production CCTM executable. The CCTM run templates select the shared AI executable directly. The root config_cmaq.csh is copied into each new monthly directory.

**Check the actual inputs and HAP compatibility before submitting.** If your monthly directories are under /gpfs/shared/nosha/defra/cmaq rather than cmaq_ai, supply --site-root. If your inputs are also there, supply --source-in. A common existing work directory containing ICON and BCON may be provided with --icbc-work. Files can be symlinks in the source, but the preparation script copies their resolved content into the new directory. Broken symlinks are not treated as valid files. The code cannot determine whether an existing ICON/BCON binary was compiled for CB6R5HAP; you must confirm this.

For example, set these two variables to your actual existing paths:

```bash
export SOURCE_IN="$BASE/store_io/in"
export SITE_ROOT="$BASE"

# If your data and working month directories are in the production project:
# export SOURCE_IN=/gpfs/shared/nosha/defra/cmaq/store_io/in
# export SITE_ROOT=/gpfs/shared/nosha/defra/cmaq

ls -ld "$SOURCE_IN"
ls -ld "$SITE_ROOT"/v5.4_ETRS89_EU50_mpi2019.8.254.7/work
```

If the specific monthly work directory is not present, the script can fall back to a common HAP work directory using --icbc-work /actual/path/to/work. The preparation checks executables, configs, required namelists and the episode GRIDDESC. It cannot verify every emission stream, meteorological field, date, boundary or site-specific input in advance. Existing parent ICON/BCON templates still use hcmaq_tshifted_2025_original.nc. Review those settings for other experiments.

## 4. Prepare and submit your first BASELINE monthly job

Start with EU50. The following example prepares July 2025, with four days total including the three-day spin-up, under the label baseline_smoke. Remove --days 4 for a complete monthly episode. Use July only if the inputs for that episode and spin-up exist.

```bash
cd "$BASE"
tcsh "$TMPL/0prep_cmaq.csh" BASELINE \
    --year 2025 --months 7 --domains EU50 \
    --days 4 --label baseline_smoke \
    --source-in "$SOURCE_IN" --site-root "$SITE_ROOT"
```

Add --dry-run to check the plan and required files without writing anything. Add --queue YOUR_CURRENT_RESERVATION to generate qsub -q commands for your actual queue (the R688571 value in the original script is not assumed to be active). Without --queue, ordinary qsub commands are generated. Do not use a stale reservation ID.

The script does not submit any jobs. It generates:

```text
$BASE/experiments/baseline_smoke/
    experiment.json
    store_io/
        in -> existing input tree
        out/                     independent ICON/BCON/CCTM outputs
    runs/
        v5.4_ETRS89_EU50_mpi2019.8.254.7/
            config_cmaq.csh
            episode_env.sh
            run.pbs.tmplt
            d01.7.pbs
            superrun.csh
            work/
                run_cctm.csh.tmplt
                run_cctm_nest1.csh.tmplt
                run_cctm_nest2.csh.tmplt
                run_icon_parent.csh.tmplt
                run_bcon_parent.csh.tmplt
                run_icon.csh.tmplt
                run_bcon.csh.tmplt
                ICON_v54.exe
                BCON_v54.exe
                ... namelists and site configuration
    run_ETRS89_EU50.sh
```

The generated PBS file sources the absolute path of episode_env.sh, loads the runtime libraries and changes into the correct monthly working directory. This is independent of the directory from which you submit qsub, and no qsub -V or manual export of mode/IO root is needed. Do not edit generated files while a job is running.

Review and submit:

```bash
EXP="$BASE/experiments/baseline_smoke"
cat "$EXP/run_ETRS89_EU50.sh"
cat "$EXP/runs/v5.4_ETRS89_EU50_mpi2019.8.254.7/episode_env.sh"
bash "$EXP/run_ETRS89_EU50.sh"
qstat -u "$USER"
```

Alternatively submit just the one generated d01.7.pbs directly with qsub (add your current queue if required). Check scheduler output, superrun logs and actual output:

```bash
find "$EXP/store_io/out" -name 'CCTM_ACONC*' | head
find "$EXP/store_io/out" -name 'CTM_LOG_*' | head
```

The output retains your existing CMAQ filenames and folder layout, inside the experiment's own store_io/out. Inspect the logs for the selected mode/executable and HAP inventory. Confirm a successful simulation, not just a completed PBS job. The PBS templates require the existing datecalc and gdate2jdate.ud utilities on the compute-node PATH.

### How the nesting works

| Domain | CCTM template | PBS file | MPI ranks |
| --- | --- | --- | ---: |
| EU50 | run_cctm.csh.tmplt | d01.<month>.pbs | 64 (8 x 8) |
| UK10 | run_cctm_nest1.csh.tmplt | d02.<month>.pbs | 64 (4 x 16) |
| UK2 | run_cctm_nest2.csh.tmplt | d03.<month>.pbs | 128 (8 x 16) |

The existing superrun workflow first runs parent ICON/BCON and CCTM, then nested ICON/BCON read the corresponding parent CCTM outputs. It is essential to submit EU50 first, wait for the matching episodes to finish successfully, then UK10, then UK2. Months within a domain have independent work directories and can be submitted together, subject to resource availability. Do not submit all three domain scripts simultaneously unless dependencies are independently managed.

For a full monthly BASELINE evaluation example using September 2025:

```bash
tcsh "$TMPL/0prep_cmaq.csh" BASELINE \
    --year 2025 --months 9 --domains EU50 UK10 UK2 \
    --source-in "$SOURCE_IN" --site-root "$SITE_ROOT"

EXP="$BASE/experiments/baseline"
bash "$EXP/run_ETRS89_EU50.sh"
# After successful EU50 completion:
bash "$EXP/run_ETRS89_UK10.sh"
# After successful UK10 completion:
bash "$EXP/run_ETRS89_UK2.sh"
```

This uses calendar month length + three spin-up days (34 for July, 33 for September, etc.) and automatically substitutes the current and next episode IDs. December's next episode is January of the next year. Keep the existing PBS resource requests or adjust them before submission to match the MPI decomposition and your allocation.

To prepare all 12 months, use --months 1 2 3 4 5 6 7 8 9 10 11 12. To prepare UK2 only, use --domains UK2, but the matching UK10 outputs must already exist in that same experiment's I/O root. The helper will not silently link to production parent output; the explicit fixed-boundary option below is available. Additional domains/months may be prepared later under the same label if the experiment settings match. It refuses to overwrite existing monthly directories and generates a separate timestamped submission list when adding jobs, so use the newly printed script path. For a fresh rerun use another --label.

The regular superrun templates are used by this automation. The IC/BC-only and missing-day recovery templates are legacy specialist workflows, not needed for the normal pilot sequence. The missing-day recovery template is not supported in pilot modes; use a fresh monthly label for a failed pilot rather than sharing or overwriting outputs.


### UK2-only runs using existing UK10 outputs (your current workflow)

If you already have compatible parent CCTM concentrations from your existing runs and want to evaluate the AI only inside UK2, you do not need to rerun the parent domains. Use --parent-out to point to the existing **out** directory, not to the UK10 subdirectory. The script checks all required daily parent concentration filenames for the episode, including its spin-up, and creates individual input-file links inside the new experiment. It never links the entire output directory and prevents preparation of a parent-domain job in a fixed-boundary experiment. Verify the input files actually contain HAP-compatible concentrations, all required layers, and matching timestamps/grid; existence checks alone cannot establish that. These files are read as boundary/initial condition inputs by ICON/BCON and are not modified by the child job.

Example for July 2025, using the existing production UK10 concentrations (substitute the actual path if different):

```bash
export PARENT_OUT=/gpfs/shared/nosha/defra/cmaq/store_io/out

tcsh "$TMPL/0prep_cmaq.csh" BASELINE \
    --year 2025 --months 7 --domains UK2 --label baseline_uk2 \
    --parent-out "$PARENT_OUT" \
    --source-in "$SOURCE_IN" --site-root "$SITE_ROOT"

EXP="$BASE/experiments/baseline_uk2"
bash "$EXP/run_ETRS89_UK2.sh"
```

You can use the same --domains UK2 --parent-out "$PARENT_OUT" options for TRAIN (with its split), SHADOW and AI. Use separate experiment labels and the same fixed parent data for the paired baseline and AI comparisons. For example, generate only UK2 training months with TRAIN --split train --months 1 5 7 11 --domains UK2 and the same parent-out, source-in and site-root settings; use separate dates for val/test. This is a fixed-boundary UK2 experiment, not a test of AI propagation from EU50/UK10. Do not prepare EU50 or UK10 under that same UK2 experiment label.

## 5. Prepare TRAIN runs using the same monthly workflow

No other CCTM compilation is needed. TRAIN still runs the original EBI chemistry and HAP routines, but samples each converged gas-chemistry substep into rank binary files.

For a representative initial research dataset, the example split uses January, May, July and November for training, March for validation and September for independent testing. The months are deliberately separated to avoid sharing spin-up dates across splits. Select dates with available inputs and verify actual recorded dates. Start with a smaller training experiment if disk or compute resources are limited. A stride of 1000 samples approximately 0.1% of cells per chemistry call; every accepted substep of each selected cell is recorded.

```bash
tcsh "$TMPL/0prep_cmaq.csh" TRAIN --split train \
    --year 2025 --months 1 5 7 11 --domains EU50 UK10 UK2 \
    --stride 1000 --source-in "$SOURCE_IN" --site-root "$SITE_ROOT"

tcsh "$TMPL/0prep_cmaq.csh" TRAIN --split val \
    --year 2025 --months 3 --domains EU50 UK10 UK2 \
    --stride 1000 --source-in "$SOURCE_IN" --site-root "$SITE_ROOT"

tcsh "$TMPL/0prep_cmaq.csh" TRAIN --split test \
    --year 2025 --months 9 --domains EU50 UK10 UK2 \
    --stride 1000 --source-in "$SOURCE_IN" --site-root "$SITE_ROOT"
```

Review the generated PBS resource requests and submission scripts. Each split has a separate experiment root. For each split, submit in the same domain order as BASELINE:

```bash
EXP="$BASE/experiments/train"
bash "$EXP/run_ETRS89_EU50.sh"
# After successful EU50 completion:
bash "$EXP/run_ETRS89_UK10.sh"
# After successful UK10 completion:
bash "$EXP/run_ETRS89_UK2.sh"
```

Repeat with EXP="$BASE/experiments/val" and EXP="$BASE/experiments/test". All three splits run in TRAIN mode because labels must come from EBI. The example collects data from all three grids. For domain-specific experiments, choose only the domains needed and prepare matching parent outputs first, or explicitly use --parent-out as shown in step 4. Do not use test data for model selection.

The binary data are written under:

```text
$BASE/training_data_hap/train/train/GRID/CTM_APPL/EXECUTION_ID/rank_*.bin
$BASE/training_data_hap/val/val/GRID/CTM_APPL/EXECUTION_ID/rank_*.bin
$BASE/training_data_hap/test/test/GRID/CTM_APPL/EXECUTION_ID/rank_*.bin
```

Every invocation also writes rank_*.schema metadata. The repeated split/label components allow separate labelled experiments within each split. Check disk usage and records before preparing data:

```bash
du -sh "$BASE/training_data_hap"/*
find "$BASE/training_data_hap" -name 'rank_*.schema' | head
find "$BASE/training_data_hap" -name 'rank_*.bin' | head
```

Training data include pre-substep gas concentrations, base reaction constants, eight physical/time features and post-substep EBI concentrations. Do not train directly from hourly ACONC. The schema fingerprint matches the chemistry implementation and input ordering.

## 6. Prepare training, validation and test datasets

Activate your existing site-compatible Python/PyTorch environment (CPU or CUDA). Use an allocation with sufficient memory/storage. Install the remaining dependencies if needed:

```bash
python -m pip install -r "$PKG/requirements.txt"
```

Use the raw rank files after the simulations finish:

```bash
prepare_split() {
    local split="$1"
    local -a runs
    mapfile -d '' -t runs < <(
        find "$BASE/training_data_hap/$split/$split" \
            -type f -name 'rank_*.schema' -printf '%h\0' | sort -zu
    )
    if (( ${#runs[@]} == 0 )); then
        echo "No records for $split" >&2
        return 1
    fi
    python "$PKG/python/prepare.py" \
        --out "$BASE/prepared_hap/$split" "${runs[@]}"
}
prepare_split train && prepare_split val && prepare_split test
```

If you selected custom labels, replace the second split component with the appropriate label. Prepared output directories must not already exist. Check summary.json and schema.json for counts, dates and consistent source fingerprints. The training/evaluation code rejects date overlap across train, val and test.

## 7. Train the neural network

Within an appropriate CPU or GPU allocation with your Python environment active:

```bash
export TRAIN_DATA="$BASE/prepared_hap/train"
export VAL_DATA="$BASE/prepared_hap/val"
export MODEL_OUT="$BASE/models/cb6r5hap_substep"
bash "$PKG/scripts/train_hx1.sh" \
    --width 128 --blocks 2 --batch 2048 --epochs 40 --threads 4

ls -lh "$MODEL_OUT"
```

The launcher uses CPU or GPU automatically; use --device cpu or --device cuda if needed. Adjust --threads to the actual allocation. This is a starting configuration, not optimized hyperparameters. The exported model.bin is the only weights file required by CCTM inference. Keep the training configuration, schema and history for reproducibility.

## 8. Offline evaluation

```bash
source "$PKG/scripts/hx1_env.sh" runtime
export MODEL_OUT="$BASE/models/cb6r5hap_substep"
python "$PKG/python/evaluate.py" \
    --train "$BASE/prepared_hap/train" \
    --val "$BASE/prepared_hap/val" \
    --test "$BASE/prepared_hap/test" \
    --model "$MODEL_OUT/model.bin" \
    --lib "$PKG/build/libcmaq_ai.so" \
    --out "$BASE/evaluation/offline"
```

Check per-species bias, RMSE, chemical changes and accepted coverage on independent data, including radicals, ozone, NOx, aerosol precursors and benzene. Finite and range guards are not a formal uncertainty estimator; chemical-family conservation and stability need separate assessment.

## 9. Prepare SHADOW and AI simulations, exactly as monthly BASELINE

Use the same evaluation month, inputs, spin-up, domain configuration and model as the full baseline in step 4. SHADOW retains EBI results while comparing AI predictions. It needs the model file:

```bash
tcsh "$TMPL/0prep_cmaq.csh" SHADOW \
    --year 2025 --months 9 --domains EU50 UK10 UK2 \
    --model "$MODEL_OUT/model.bin" \
    --source-in "$SOURCE_IN" --site-root "$SITE_ROOT"

EXP="$BASE/experiments/shadow"
bash "$EXP/run_ETRS89_EU50.sh"
# After success:
bash "$EXP/run_ETRS89_UK10.sh"
# After success:
bash "$EXP/run_ETRS89_UK2.sh"
```

Check the logs (CMAQ_AI STEP), acceptance and gas prediction errors. Compare actual SHADOW concentrations to patched BASELINE. Only after satisfactory offline and SHADOW checks, prepare AI:

```bash
tcsh "$TMPL/0prep_cmaq.csh" AI \
    --year 2025 --months 9 --domains EU50 UK10 UK2 \
    --model "$MODEL_OUT/model.bin" \
    --source-in "$SOURCE_IN" --site-root "$SITE_ROOT"

EXP="$BASE/experiments/ai"
bash "$EXP/run_ETRS89_EU50.sh"
# After success:
bash "$EXP/run_ETRS89_UK10.sh"
# After success:
bash "$EXP/run_ETRS89_UK2.sh"
```

The AI mode predicts the gas trajectory at nominal substeps and calls native HAP degradation using those predicted concentrations. A rejected intermediate prediction falls back to full-cell EBI before HAP state is altered. Parent and nested output are produced independently for each experiment, so AI boundary propagation is included in the end-to-end comparison. Start with short runs before long episodes. No scientific accuracy or speedup is guaranteed.

## 10. Compare model output and runtime

Example matching ACONC files for UK2, after successful September simulations:

```bash
mkdir -p "$BASE/evaluation"
B="$BASE/experiments/baseline/store_io/out/ETRS89_UK2/cctm/e20250901"
A="$BASE/experiments/ai/store_io/out/ETRS89_UK2/cctm/e20250901"
F=CCTM_ACONC_v54_intel_erg_20250915.nc
python "$PKG/python/compare_cctm.py" \
    --baseline "$B/$F" --ai "$A/$F" \
    --all-species --all-layers \
    --out "$BASE/evaluation/uk2_20250915.csv"

python "$PKG/python/timing.py" "$A"/LOGS/CTM_LOG_*
```

Confirm actual output filenames before running the commands. Use matching dates, grid, units and layers. Compare all pollutants and HAP components, including BENZENE, BENAPY, ABENAPY and modal AAS, ACD, ANI and APB. Use your existing post-processing for PM2.5/PM10, total BaP, metals, annual NO2, MDA8 ozone, AOT40 and exceedances. Aerosols can change indirectly because gas chemistry supplies aerosol precursors. SHADOW does not directly assess HAP error, so compare actual AI HAP outputs to BASELINE.

Measure full CCTM elapsed time, core-hours, accepted/fallback fractions and chemistry timers at identical MPI layouts, CPU bindings and thread counts. Speedup = baseline elapsed time / AI elapsed time. The scientific qualification should also compare patched BASELINE to an independently unmodified HAP-enabled EBI build without ISAM to isolate the current-cell photolysis ordering correction. That separate conventional build is not necessary to generate training data. No changes to production CCTM are required.

## 11. Common issues

| Symptom | Action |
| --- | --- |
| cblas.h not found | Source hx1_env.sh build; verify the selected OpenBLAS module and BLAS_CFLAGS/BLAS_LIBS. |
| AI executable already compiled | Skip compilation. Source hx1_env.sh runtime and verify ldd. |
| Missing ICON/BCON or .cfg | Supply --site-root or --icbc-work with working CB6R5HAP site files. |
| Missing GRIDDESC | Correct --source-in or the episode/domain. |
| Existing monthly directory | Use a fresh --label or prepare only missing domains/months. No overwrite. |
| Missing parent concentrations | Complete matching parent jobs in the same experiment first, or use --parent-out for a fixed-boundary nested-only run. |
| No rank files | Verify TRAIN mode, split, sampling stride, CCTM completion and raw data directory. |
| Schema/date mismatch | Verify independent dates and consistent mechanism and source fingerprint. |
| Slow AI or high fallback | Check coverage, duplicated rate preparation, BLAS and MPI layout. Retain EBI until validated. |

The preparation script is intended for normal monthly runs. It does not submit jobs, delete existing results, copy production CCTM, or automatically infer local datasets or reservation IDs. Review the generated files and check the first run on HX1 before scaling up.

For advanced details, see [technical documentation](CMAQ_AI/README.md) and [test status](CMAQ_AI/TEST_STATUS.txt).

## Scientific references and upstream code

- [US EPA CMAQ v5.4 source](https://github.com/USEPA/CMAQ/tree/5.4)
- [WRF-Chem AI photochemistry preprint (2024)](https://doi.org/10.22541/essoar.172656682.23681735/v1)
- [Deep Learning Emulator Towards Both Forward and Adjoint Modes of Atmospheric Gas-Phase Chemical Process (2025)](https://doi.org/10.3390/atmos16091109)

Retain the original CMAQ source notices and applicable upstream licensing provisions. The AI implementation is a research extension, not an official EPA CMAQ release.
