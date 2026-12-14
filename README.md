# CMAQ-AI: accelerated gas-phase chemistry for CMAQ v5.4

A research implementation of a hybrid physics–AI chemical transport model for the UK CMAQ modelling system on Imperial College London's HX1 HPC. The aim is to reduce the computational cost of gas-phase chemical integration while retaining the rest of CCTM.

**Status: experimental research pilot (v0.2).** The native interface and synthetic/mock tests have passed, but the real Intel MPI build, atmospheric training, full coupled accuracy, chemical conservation and runtime improvement have not yet been demonstrated on HX1. No pretrained atmospheric model is included. Do not use this implementation for operational or regulatory reporting until validated.

## Start here

- [HX1 installation and end-to-end user guide](docs/HX1_USER_GUIDE.md): installation, compiling, running the parent and nested domains, generating data, training, evaluation and timing.
- [Technical documentation](CMAQ_AI/README.md): input/output schema, emulator architecture, Fortran/C++ coupling, generic build instructions and limitations.
- [Test status](CMAQ_AI/TEST_STATUS.txt): completed checks and outstanding validation.

## How it works

```mermaid
flowchart TD
    A["Standard CMAQ: EBI chemistry"] --> B["TRAIN: capture solver inputs and outputs"]
    B --> C["Prepare independent train / validation / test datasets"]
    C --> D["Train PyTorch residual neural network"]
    D --> E["Export model.bin"]
    E --> F["Independent offline test"]
    F --> G["SHADOW: compare against EBI, retain EBI"]
    G --> H["AI: batched C++/CBLAS prediction"]
    H --> I{"Prediction passes validity checks?"}
    I -->|Yes| J["Use predicted concentrations"]
    I -->|No| K["Run original EBI solver"]
    J --> L["Continue normal CCTM processes"]
    K --> L
```

The neural network learns the mapping from pre-chemistry species concentrations, reaction-rate constants and physical/time-step inputs to post-chemistry concentrations. It does not replace WRF, MCIP, SMOKE, MEGAN, emissions, transport, deposition, clouds or aerosol modules. Aerosol concentrations can still change indirectly when gas chemistry changes.

Training uses Python/PyTorch on CPU or GPU; inference uses C++ and CBLAS within MPI-based CCTM, without requiring Python or a GPU during CCTM execution.

## Model configurations

The existing templates use `cb6r5hap_ae7_aq` and ISAM. The current AI pilot instead uses `cb6r5_ae7_aq`, with HAP degradation, ISAM, DDM and integrated reaction-rate analysis unsupported. Do not disable scientifically required processes merely to obtain acceleration. Use the non-HAP EBI pilot for like-for-like comparisons.

| Mode | Behaviour |
| --- | --- |
| ORIGINAL (default) | Existing HAP/ISAM run configuration and original executable |
| BASELINE | Non-HAP pilot executable, original EBI solver |
| TRAIN | Non-HAP EBI solver with paired training-data extraction |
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

The build patches a separate generated copy of `hrdriver.F`, at the `HRSOLVER` call. It does not overwrite the production chemistry source or executable. The repository does not contain the full set of HX1 binaries, input datasets, generated build directories or trained weights.

## Quick start on HX1

Installation root:

```text
/gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd
```

For an existing clean Git checkout:

```bash
cd /gpfs/shared/nosha/defra/cmaq_ai/v5.4.tmplt_mpi2019.8.254_amd
git fetch origin
git switch cmaq-ai-hx1
git pull --ff-only origin cmaq-ai-hx1
```

Load the working Intel MPI/netCDF/Fortran environment and CBLAS dependencies, then run:

```bash
tcsh CMAQ_AI/scripts/build_hx1.csh
```

Expected pilot executable: `CMAQ_AI/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe`.

Read the [full HX1 guide](docs/HX1_USER_GUIDE.md) before submitting simulations. In particular, prepare compatible non-HAP initial/boundary conditions and DESID mappings, set independent pilot output roots, and start with BASELINE and TRAIN rather than AI.

## Scientific references and upstream code

- [US EPA CMAQ v5.4 source](https://github.com/USEPA/CMAQ/tree/5.4)
- [WRF-Chem AI photochemistry preprint (2024)](https://doi.org/10.22541/essoar.172656682.23681735/v1)
- [Deep Learning Emulator Towards Both Forward and Adjoint Modes of Atmospheric Gas-Phase Chemical Process (2025)](https://doi.org/10.3390/atmos16091109)

Retain the original CMAQ source notices and applicable upstream licensing provisions. The AI implementation is a research extension, not an official EPA CMAQ release.
