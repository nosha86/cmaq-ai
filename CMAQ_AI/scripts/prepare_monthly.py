#!/usr/bin/env python3
"""Prepare independent monthly CMAQ-AI jobs; never submit or alter production."""
import argparse
import calendar
import datetime as dt
import json
import os
from pathlib import Path
import re
import shlex
import shutil

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT.parent
GRIDS = {"EU50": ("ETRS89_EU50", "d01"), "UK10": ("ETRS89_UK10", "d02"), "UK2": ("ETRS89_UK2", "d03")}
TEMPLATES = ("run_cctm.csh.tmplt", "run_cctm_nest1.csh.tmplt",
             "run_cctm_nest2.csh.tmplt", "run_icon_parent.csh.tmplt",
             "run_bcon_parent.csh.tmplt", "run_icon.csh.tmplt", "run_bcon.csh.tmplt")
REQUIRED = ("ICON_v54.exe", "BCON_v54.exe", "ICON_v54.cfg", "BCON_v54.cfg",
            "CMAQ_Control_DESID.nml", "CMAQ_Control_Misc.nml",
            "CMAQ_Control_DESID_cb6r5hap_ae7_aq.nml")
AI_EXE = ROOT / "CMAQ_AI/build/BLD_CCTM_v54_intel/CCTM_v54_AI.exe"
def fail(message):
    raise SystemExit(str(message))
def write(path, content, executable=False):
    with path.open("x") as f:
        f.write(content)
    if executable:
        path.chmod(0o755)
def episode(year, month):
    return f"e{year:04d}{month:02d}01"
def next_month(year, month):
    return (year + 1, 1) if month == 12 else (year, month + 1)
def work_name(grid, month):
    return f"v5.4_{grid}_mpi2019.8.254.{month}"
def candidates(site_root, icbc_work, grid, month):
    return [site_root / work_name(grid, month) / "work", icbc_work, ROOT / "work"]
def usable_file(name, dirs):
    for d in dirs:
        if d is not None and (d / name).is_file():
            return d / name
    return None
def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=["BASELINE", "TRAIN", "SHADOW", "AI"])
    p.add_argument("--year", type=int, default=2025)
    p.add_argument("--months", type=int, nargs="+", required=True)
    p.add_argument("--domains", nargs="+", choices=list(GRIDS), default=list(GRIDS))
    p.add_argument("--split", choices=["train", "val", "test"])
    p.add_argument("--label", help="experiment name; default: mode or training split")
    p.add_argument("--source-in", type=Path, default=BASE / "store_io/in")
    p.add_argument("--site-root", type=Path, default=BASE,
                   help="parent of existing working monthly directories")
    p.add_argument("--icbc-work", type=Path, help="fallback work directory with HAP ICON/BCON and configs")
    p.add_argument("--parent-out", type=Path, help="existing compatible parent out directory; only for UK10-only or UK2-only fixed-boundary tests")
    p.add_argument("--model", type=Path)
    p.add_argument("--stride", type=int, default=1000)
    p.add_argument("--days", type=int, help="short test duration including 3 spin-up days; default full month")
    p.add_argument("--queue", help="optional current PBS reservation/queue; never hard-coded")
    p.add_argument("--openblas", default=os.environ.get("CMAQ_AI_OPENBLAS_MODULE", "OpenBLAS/0.3.23-GCC-12.3.0"))
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args()
    if a.mode == "TRAIN" and not a.split:
        p.error("TRAIN requires --split train, val or test")
    if a.mode != "TRAIN" and a.split:
        p.error("--split is only for TRAIN")
    if a.mode in ("SHADOW", "AI") and (not a.model or not a.model.is_file()):
        p.error("SHADOW/AI require --model pointing to an existing model.bin")
    if a.mode in ("BASELINE", "TRAIN") and a.model:
        p.error("BASELINE/TRAIN do not need --model")
    if not all(1 <= m <= 12 for m in a.months) or len(set(a.months)) != len(a.months):
        p.error("months must be unique values 1 to 12")
    if len(set(a.domains)) != len(a.domains):
        p.error("domains must be unique")
    if a.parent_out and (len(a.domains) != 1 or a.domains[0] not in ("UK10", "UK2")):
        p.error("--parent-out requires exactly one nested domain, UK10 or UK2")
    if not 1901 <= a.year <= 2099:
        p.error("year must be 1901 through 2099")
    if a.stride < 1 or (a.days is not None and not 4 <= a.days <= min(calendar.monthrange(a.year, m)[1]+3 for m in a.months)):
        p.error("stride must be positive; --days must be 4 through month length + 3")
    label = a.label or (a.split if a.mode == "TRAIN" else a.mode.lower())
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", label):
        p.error("label must contain only letters, digits, underscores or hyphens")
    if a.queue and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.@-]*", a.queue):
        p.error("invalid queue")
    exp = BASE / "experiments" / label
    io = exp / "store_io"
    raw = BASE / "training_data_hap" / a.split / label if a.split else None
    source = a.source_in.resolve()
    if not source.is_dir():
        fail(f"Input tree missing: {source}; specify --source-in")
    if not AI_EXE.is_file() or not os.access(AI_EXE, os.X_OK):
        fail(f"Compile CMAQ-AI first: {AI_EXE}")
    fixed_parent = a.parent_out.resolve() if a.parent_out else None
    if fixed_parent and (not fixed_parent.is_dir() or fixed_parent == io / "out" or exp in fixed_parent.parents):
        fail(f"Invalid external parent output root: {fixed_parent}")
    manifest = {"mode": a.mode, "split": a.split, "year": a.year, "source_in": str(source),
                "model": str(a.model.resolve()) if a.model else None,
                "openblas": a.openblas, "stride": a.stride, "days": a.days,
                "parent_out": str(fixed_parent) if fixed_parent else None,
                "fixed_child": a.domains[0] if fixed_parent else None}
    if exp.exists():
        mf = exp / "experiment.json"
        if not mf.is_file() or json.loads(mf.read_text()) != manifest:
            fail(f"Experiment {exp} has a different configuration; choose --label")
        if not (io / "in").is_symlink() or (io / "in").resolve() != source or not (io / "out").is_dir() or (io / "out").is_symlink():
            fail(f"Unsafe or missing experiment I/O tree: {io}")
    if exp.is_symlink() or (BASE / "experiments").is_symlink() or io.is_symlink() or (exp / "runs").is_symlink():
        fail("Experiment, runs and I/O roots must be real directories")
    for name in TEMPLATES:
        if not (ROOT / "work" / name).is_file():
            fail(f"Missing template: {name}")
    sr_template = (ROOT / "superrun.csh.tmplt").read_text()
    for key in ("1111111111", "2222222222", "3333333333", "4444444444", "7777777777", "8888888888"):
        if key not in sr_template:
            fail(f"Missing superrun placeholder {key}")
    for dom in a.domains:
        template = ROOT / f"run.pbs_{GRIDS[dom][0]}.tmplt"
        if template.read_text().count("# CMAQ_AI_EPISODE_ENV") != 1:
            fail(f"Missing/duplicate episode marker in {template}")
    jobs = []
    parent_links = []
    for dom in GRIDS:
        if dom not in a.domains:
            continue
        grid, code = GRIDS[dom]
        for m in sorted(a.months):
            dest = exp / "runs" / work_name(grid, m)
            ep = episode(a.year, m)
            ny, nm = next_month(a.year, m)
            days = a.days or calendar.monthrange(a.year, m)[1] + 3
            # Existing production-style episode directories are sources only.
            dirs = candidates(a.site_root.resolve(), a.icbc_work.resolve() if a.icbc_work else None, grid, m)
            missing = [f for f in REQUIRED if usable_file(f, dirs) is None]
            for f in REQUIRED[:2]:
                exe = usable_file(f, dirs)
                if exe is not None and not os.access(exe, os.X_OK):
                    missing.append(f + " (not executable)")
            if missing:
                fail(f"{grid} month {m}: missing {', '.join(missing)}; use --site-root or --icbc-work")
            met = source / "met" / grid / ep
            if not (met / "GRIDDESC").is_file():
                fail(f"Missing GRIDDESC: {met}; check input root and episode")
            if fixed_parent:
                parent_grid = GRIDS["EU50" if dom == "UK10" else "UK10"][0]
                start = dt.date(a.year, m, 1) - dt.timedelta(days=3)
                for offset in range(days):
                    day = start + dt.timedelta(days=offset)
                    fname = f"CCTM_CONC_v54_intel_erg_{day:%Y%m%d}.nc"
                    rel = Path(parent_grid) / "cctm" / ep / fname
                    src = fixed_parent / rel
                    target = io / "out" / rel
                    if not src.is_file() or src.stat().st_size == 0:
                        fail(f"Missing fixed parent concentration file: {src}")
                    if target.exists() or target.is_symlink():
                        if not target.is_symlink() or target.resolve() != src.resolve():
                            fail(f"Unexpected existing parent file: {target}")
                    else:
                        parent_links.append((src.resolve(), target))
            if dest.exists() or dest.is_symlink():
                fail(f"Job directory exists: {dest}; use a fresh label or prepare only new months/domains")
            jobs.append((dom, grid, code, m, ep, episode(ny, nm), days,
                         calendar.monthrange(ny, nm)[1] + 3, dest, dirs))
    print(f"Mode={a.mode} split={a.split} I/O={io}")
    for _, grid, _, m, ep, _, days, _, dest, _ in jobs:
        print(f"{grid} month {m}: {ep}, {days} days incl. spin-up -> {dest}")
    if fixed_parent:
        print(f"Fixed external parent outputs: {fixed_parent}; {len(parent_links)} file links to stage")
    if a.dry_run:
        return
    if not exp.exists():
        exp.mkdir(parents=True)
        (io / "out").mkdir(parents=True)
        (io / "in").symlink_to(source, target_is_directory=True)
        write(exp / "experiment.json", json.dumps(manifest, indent=2) + "\n")
    if raw is not None:
        raw.mkdir(parents=True, exist_ok=True)
    # The experiment manifest locks the child domain when external boundaries are used.
    # Link individual concentration inputs, never a writable output directory.
    for source_file, target in parent_links:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.symlink_to(source_file)
    commands = {}
    for dom, grid, code, m, ep, nxt, days, nextdays, dest, dirs in jobs:
        work = dest / "work"
        work.mkdir(parents=True)
        shutil.copy2(ROOT / "config_cmaq.csh", dest / "config_cmaq.csh")
        # Copy available input/config files, dereference valid symlinks, omit logs,
        # generated run scripts, old CCTM binaries and large compiled source trees.
        for directory in reversed(dirs):
            if directory is None or not directory.is_dir():
                continue
            for f in directory.iterdir():
                if f.is_file() and (f.suffix in {".nml", ".cfg", ".csv", ".dat", ".txt", ".EXT", ".ctl", ".def"}
                                    or f.name in REQUIRED[:2]):
                    if not f.name.startswith("CCTM_") and not f.name.startswith("CTM_"):
                        shutil.copy2(f, work / f.name)
        for name in REQUIRED:
            source_file = ROOT / "work" / name if name.endswith(".nml") and (ROOT / "work" / name).is_file() else usable_file(name, dirs)
            shutil.copy2(source_file, work / name)
        for name in TEMPLATES:
            shutil.copy2(ROOT / "work" / name, work / name)
        # The current CCTM templates use the shared AI executable directly.
        # Do not create a production ISAM CCTM_v54.exe link.
        env = {"CMAQ_AI_ROOT": str(ROOT), "CMAQ_AI_WORK_ROOT": str(dest),
               "CMAQ_AI_MODE": a.mode, "CMAQ_AI_IO_ROOT": str(io),
               "CMAQ_AI_OPENBLAS_MODULE": a.openblas,
               "CMAQ_AI_DESID_NML": str(work / "CMAQ_Control_DESID_cb6r5hap_ae7_aq.nml"),
               "compiler": "intel", "compilerVrsn": "Empty",
               "OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1", "MKL_NUM_THREADS": "1"}
        if raw is not None:
            env.update(CMAQ_AI_DATA_ROOT=str(raw), CMAQ_AI_STRIDE=str(a.stride))
        if a.model:
            env["CMAQ_AI_MODEL"] = str(a.model.resolve())
        write(dest / "episode_env.sh",
              "unset CMAQ_AI_BUILD CMAQ_AI_MODEL CMAQ_AI_DATA CMAQ_AI_DATA_ROOT CMAQ_AI_STRIDE\n"
              + "".join(f"export {k}={shlex.quote(v)}\n" for k, v in env.items()))
        sr = (ROOT / "superrun.csh.tmplt").read_text()
        for key, value in zip(("1111111111","2222222222","3333333333","4444444444","7777777777","8888888888"),
                              (ep, nxt, str(days), str(nextdays), grid, code)):
            if key not in sr:
                fail(f"Missing superrun placeholder {key}")
            sr = sr.replace(key, value)
        write(dest / "superrun.csh", sr, True)
        template = ROOT / f"run.pbs_{grid}.tmplt"
        shutil.copy2(template, dest / "run.pbs.tmplt")
        pb = template.read_text()
        marker = "# CMAQ_AI_EPISODE_ENV"
        if pb.count(marker) != 1:
            fail(f"Missing/duplicate episode marker in {template}")
        pb = pb.replace(marker, f"source {shlex.quote(str(dest / 'episode_env.sh'))} || exit 2")
        pbs = dest / f"{code}.{m}.pbs"
        write(pbs, pb, True)
        cmd = ["qsub"] + (["-q", a.queue] if a.queue else []) + [str(pbs)]
        commands.setdefault(grid, []).append(shlex.join(cmd))
    # Regenerate a submission list for each set prepared in this invocation.
    # Existing lists remain untouched so a later invocation cannot re-submit old jobs.
    for grid, lines in commands.items():
        submit = exp / f"run_{grid}.sh"
        if submit.exists():
            stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            submit = exp / f"run_{grid}_{stamp}.sh"
        write(submit, "#!/bin/bash\nset -e\n" + "\n".join(lines) + "\n", True)
        print("Review then run:", submit)
    if fixed_parent:
        print("No jobs submitted. Fixed parent concentrations staged; verify HAP compatibility and time coverage.")
    else:
        print("No jobs submitted. Complete EU50 before UK10, and UK10 before UK2 for matching episodes.")
if __name__ == "__main__":
    main()
