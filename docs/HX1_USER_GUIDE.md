# CMAQ-AI on HX1: installation and user guide

Version 0.2 research pilot | Updated 14 December 2026

This guide is specific to the uploaded CMAQ v5.4 source tree, the Intel MPI configuration and the three UK domain templates. Commands below use Bash unless otherwise stated. Values marked as examples must be checked against the actual experiment. No atmospheric weights are supplied.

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

Set these three environment variables in every new shell used for the commands below. Do not overwrite a working production directory with a clone. The branch retains the original source and adds the pilot. Some tracked work-directory symbolic links point to build directories not committed to Git; restore the required site files/binaries from the original installation rather than assuming a clone is runnable.

## 2. Build the native interface and CCTM

Use an appropriate HX1 allocation and the same compiler and MPI environment as the existing CMAQ build. The repository's configuration references Intel and the existing I/O API libraries. The PBS templates load the following netCDF modules:

```bash
cd "$ROOT"
module load netCDF/4.9.2-iimpi-2023a
module load netCDF-Fortran/4.6.1-iimpi-2023a
command -v mpiifort
command -v g++
command -v python3
command -v tcsh
```

Check that your site BLAS provides CBLAS headers and functions. The native build defaults to `-lblas`; if your BLAS uses different paths or library flags, set `BLAS_CFLAGS` and `BLAS_LIBS` to the site-specific values. Do not guess the HX1 module name or switch Fortran compiler families.

```bash
set -o pipefail
tcsh CMAQ_AI/scripts/build_hx1.csh 2>&1 | tee build_cmaq_ai.log
test -x "$PKG/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
ldd "$PKG/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
```

The script compiles `ai_hooks.o` and `libcmaq_ai.so`, generates a separate CCTM Makefile, patches its copied `hrdriver.F`, and links the native objects. Check the log for failures and unresolved libraries. If rebuilding, archive the existing pilot BLD directory first; the build intentionally refuses to overwrite it. Retain the original executable and build configuration. See the [technical guide](../CMAQ_AI/README.md) for manual patching details.

## 3. Prepare an independent pilot experiment

The AI build uses standard `cb6r5_ae7_aq`, not the production `cb6r5hap_ae7_aq`. Pilot templates set ISAM off. The Fortran guard also rejects degradation, reaction-rate analysis, DDM and other unsupported solver configurations. You must use consistent non-HAP emissions mappings and IC/BC species definitions.

Before running:

- Choose a short, representative episode with adequate spin-up. Use the same meteorology, emissions, grid, chemistry interval, rank count and model options for every comparison.
- Verify non-HAP-compatible ICON/BCON executables, initial/boundary concentrations, species lists, namelists, emission streams, photolysis files and restart files. Do not use a HAP/ISAM restart as a pilot restart. The working ICON/BCON binaries are not provided in Git.
- Select a reviewed UK DESID namelist for standard CB6R5. The example below is a candidate from the repository, not a validated mapping for every episode.
- Use one independent working copy per concurrent episode/job: `superrun.csh` generates and removes scripts under `work/`. Do not run concurrent jobs sharing those paths.

Create the example pilot directory. Substitute the real input tree; never link the pilot `out` directory to production outputs.

```bash
export SOURCE_IN=/path/to/existing/store_io/in
test -d "$SOURCE_IN" || { echo "Set SOURCE_IN to the real input tree"; exit 1; }
export CMAQ_AI_IO_ROOT="$AI_BASE/store_io_pilot_baseline"
mkdir -p "$CMAQ_AI_IO_ROOT/out"
ln -s "$SOURCE_IN" "$CMAQ_AI_IO_ROOT/in"
export CMAQ_AI_DESID_NML="$ROOT/work/CMAQ_Control_DESID_cb6r5_ae7_aq_01.nml"
test -f "$CMAQ_AI_DESID_NML"
```

The symlink command is for a fresh root only. Check with `readlink -f` that `out` resolves to the pilot directory. If additional inputs are required outside `in`, supply them in the pilot tree following your existing configuration. Keep shared inputs read-only during simulations.

## 4. Configure the domains and submit the EBI baseline

| Domain | CCTM template | PBS template |
| --- | --- | --- |
| ETRS89_EU50 | work/run_cctm.csh.tmplt | run.pbs_ETRS89_EU50.tmplt |
| ETRS89_UK10 | work/run_cctm_nest1.csh.tmplt | run.pbs_ETRS89_UK10.tmplt |
| ETRS89_UK2 | work/run_cctm_nest2.csh.tmplt | run.pbs_ETRS89_UK2.tmplt |

Keep the existing episode-generation workflow. Render the date, domain, episode and other placeholders in the templates as usual. The generated `superrun.csh` creates the relevant CCTM, ICON and BCON scripts. The `.tmplt` files are not completed runnable scripts.

Start with the parent domain; validate its output before running the first and second nests in sequence. For an end-to-end comparison, each experiment should generate its own consistent parent boundaries and restart files. For isolated nest-only comparisons, use the same independently prepared compatible boundaries.

```bash
export CMAQ_AI_MODE=BASELINE
export CMAQ_AI_WORK_ROOT="$ROOT"  # or the absolute path of a separate rendered episode copy
# Confirm that the selected directory contains the generated superrun.csh and dependencies.
test -f "$CMAQ_AI_WORK_ROOT/superrun.csh"
qsub -V /path/to/rendered/pilot_job.pbs
```

The last path must be the actual rendered PBS job file. Check PBS resource requests against `NPCOL * NPROW` in the rendered CCTM script. The parent template originally uses 8 x 8 MPI ranks; retain or adjust decomposition according to your actual allocation. Pass variables to compute jobs explicitly or with `qsub -V`, and check the logged mode and executable before accepting results. Do not use ORIGINAL/HAP/ISAM output as the numerical baseline for the non-HAP AI pilot.

## 5. Generate paired training data

Create fresh independent pilot I/O roots using the procedure in section 3, for TRAIN, validation and held-out test periods. Use separate raw roots for each split. Example training configuration:

```bash
export CMAQ_AI_MODE=TRAIN
export CMAQ_AI_IO_ROOT="$AI_BASE/store_io_pilot_train"
export CMAQ_AI_DATA_ROOT="$AI_BASE/training_data/train"
export CMAQ_AI_STRIDE=1000
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
export MKL_NUM_THREADS=1
mkdir -p "$CMAQ_AI_DATA_ROOT"
qsub -V /path/to/rendered/training_job.pbs
```

Ensure the training I/O root already contains the input tree and a fresh output directory. The template creates a unique `CMAQ_AI_DATA` directory per CCTM invocation:

```text
training_data/train/GRID_NAME/CTM_APPL/EXECUTION_ID/
  rank_*.schema
  rank_*.bin
```

A stride of 1000 retains approximately 0.1% of sampled cells per chemistry call. The sampler is deterministic, not stratified. Each record contains pre-EBI native species concentrations, reaction-rate constants and eight physical/time inputs, plus post-EBI concentrations. Do not use hourly ACONC output to construct the training target.

Inspect sample counts, schema, logs and disk usage. Repeat with `CMAQ_AI_DATA_ROOT="$AI_BASE/training_data/val"` and `.../test` and different dates. The driver remains in TRAIN mode for every split, since all labels must come from EBI.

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
    local raw="$AI_BASE/training_data/$split"
    local out="$AI_BASE/prepared/$split"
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

Within a suitable CPU or GPU allocation, run:

```bash
export TRAIN_DATA="$AI_BASE/prepared/train"
export VAL_DATA="$AI_BASE/prepared/val"
export MODEL_OUT="$AI_BASE/models/cb6r5_pilot_v01"
bash "$PKG/scripts/train_hx1.sh" \
    --width 128 --blocks 2 --batch 2048 --epochs 40
```

The launcher chooses CPU or GPU automatically; `--device cpu` or `--device cuda` can override it. Its default thread count is 4 when SLURM_CPUS_PER_TASK is not set; on PBS pass `--threads` appropriate to the allocation. Use a new model output directory for each experiment.

The initial model is a residual MLP. Hyperparameters above are a starting point, not an optimized configuration. The exported `model.bin` is the only neural-network weight file required during operational inference. Retain `weights.pt`, transform statistics, schema, configuration and training history for reproducibility.

## 8. Independent offline evaluation

```bash
export CMAQ_AI_MODEL="$MODEL_OUT/model.bin"
python "$PKG/python/evaluate.py" \
    --train "$TRAIN_DATA" --val "$VAL_DATA" \
    --test "$AI_BASE/prepared/test" \
    --model "$CMAQ_AI_MODEL" \
    --lib "$PKG/build/libcmaq_ai.so" \
    --out "$AI_BASE/evaluation/offline_v01"
```

Review species-level bias, RMSE, MAE, log errors, change-sign agreement and acceptance coverage. Check ozone, NO/NO2, OH/HO2, nighttime radicals, HNO3, SO2, VOCs, PAN and aerosol precursors, as well as every remaining species. A high correlation alone is not evidence that the emulator reproduces chemical changes correctly.

The native inference guard rejects nonfinite, negative and out-of-range predictions. This is a heuristic, not a formal estimate of uncertainty. Exact elemental conservation is not enforced. Assess relevant chemical-family budgets and conservation using the actual mechanism and account for gas/aerosol exchanges. Do not deploy if errors, coverage or stability are unacceptable.

## 9. SHADOW mode, then AI mode

Use fresh pilot I/O roots with identical baseline dates, input files, rank count and restart conditions. The example assumes the roots have already been prepared as in section 3.

```bash
export CMAQ_AI_MODE=SHADOW
export CMAQ_AI_IO_ROOT="$AI_BASE/store_io_pilot_shadow"
export CMAQ_AI_MODEL="$MODEL_OUT/model.bin"
qsub -V /path/to/rendered/shadow_job.pbs
```

SHADOW predicts concentrations but uses EBI for the simulation. Examine logs for `CMAQ_AI STEP` and compare concentrations with BASELINE; investigate unexpected differences. Only after passing offline and shadow tests:

```bash
export CMAQ_AI_MODE=AI
export CMAQ_AI_IO_ROOT="$AI_BASE/store_io_pilot_ai"
qsub -V /path/to/rendered/ai_job.pbs
```

AI mode falls back to EBI for rejected predictions; missing or incompatible model metadata is a startup error. Begin with a very short test, then one day, one week, one month and an annual run only if stability and accuracy remain acceptable. Extend to nested domains and independent future-year emissions after the parent pilot is validated. A model trained on one domain or season is not automatically valid elsewhere.

## 10. Compare results and measure speed

Use corresponding output files with identical grids and time stamps. Example:

```bash
python "$PKG/python/compare_cctm.py" \
    --baseline /path/to/baseline/CCTM_ACONC_day.nc \
    --ai /path/to/ai/CCTM_ACONC_day.nc \
    --species O3 NO NO2 HNO3 SO2 \
    --all-layers --out "$AI_BASE/evaluation/coupled_v01.csv"

python "$PKG/python/timing.py" /path/to/ai/LOGS/CTM_LOG_*
```

The example species list is not exhaustive. Apply the existing CMAQ post-processing for PM2.5, PM10, annual NO2, MDA8 ozone, AOT40 and exceedances. Compare with EBI and independent observations. The generic script does not reconstruct PM or compliance metrics.

Report chemistry time, whole-CCTM elapsed time, core-hours, accepted/fallback fractions and memory for several matched repeat runs. Keep MPI decomposition, CPU binding, BLAS thread count and filesystem consistent. The chemistry timer covers a defined driver portion, not the full CMAQ or WRF workflow. Inference prepass and fallback can erase any potential speed gain. No speedup is guaranteed.

Overall speedup = baseline elapsed time / AI elapsed time.

## 11. Troubleshooting

| Symptom | First checks |
| --- | --- |
| Build directory already exists | Archive the old pilot build and rebuild; do not overwrite production. |
| Compiler or CBLAS error | Check Intel MPI, header paths, BLAS flags and compiler ABI; review the build log. |
| Unresolved shared library | Inspect `ldd` and module environment on the compute node. |
| Missing work namelist or binary | Restore required original site files or rebuild non-HAP ICON/BCON; check broken symlinks. |
| Pilot I/O root rejected | Ensure `in` and independent non-symlink `out` exist; check resolved paths. |
| DESID mapping missing | Supply the reviewed CB6R5 namelist using `CMAQ_AI_DESID_NML`. |
| Driver refuses degradation, ISAM, IRR or DDM | Use a scientifically appropriate supported pilot; do not bypass guards. |
| No rank records | Check TRAIN mode, data directory, sampling stride, CCTM exit status and rank logs. |
| Schema mismatch | Do not mix mechanisms/builds; regenerate compatible datasets and retrain. |
| Dates overlap | Reassign complete days to disjoint splits. |
| High EBI fallback | Review input distribution, rare regimes and range guards; improve training without weakening safeguards blindly. |
| AI is slower | Profile rank batches, BLAS threads, fallback rate and duplicated rate preparation; use EBI until a benefit is demonstrated. |

## 12. Validation and reproducibility checklist

- [ ] Compile the actual Intel MPI build on HX1.
- [ ] Validate non-HAP inputs, DESID, ICON and BCON.
- [ ] Compare patched BASELINE with an unmodified non-HAP EBI build.
- [ ] Confirm TRAIN and SHADOW retain EBI concentrations.
- [ ] Confirm independent training, validation and test dates.
- [ ] Demonstrate species-level accuracy, coverage and conservation.
- [ ] Check short and long coupled simulations for drift.
- [ ] Measure total elapsed time and core-hour improvement.
- [ ] Validate nested domains, seasons and future emission scenarios.
- [ ] Record Git commit, compiler/modules, run settings, model schema, weights, data manifests and results.

HAP/ISAM emulation remains a separate research development. The current package must not be considered a replacement for the production compliance or source-apportionment model.

See [technical documentation](../CMAQ_AI/README.md) and [test status](../CMAQ_AI/TEST_STATUS.txt).
