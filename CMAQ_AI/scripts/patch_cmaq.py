#!/usr/bin/env python3
"""CB6R5/HAP substep emulator: patch a copied flat build driver and solver."""
import argparse, hashlib, pathlib, re, difflib
p=argparse.ArgumentParser(); p.add_argument('driver',type=pathlib.Path); p.add_argument('--apply',action='store_true'); a=p.parse_args()
f=a.driver; s=f.read_text(); original=s
if 'CMAQ_AI_PATCH_' in s: raise SystemExit('Already patched; restore backup first.')
if not re.search(r"MECHNAME\s*\.NE\.\s*'CB6R5_AE7_AQ'",s,re.I): raise SystemExit('Not the supported CB6R5 driver')
# Fingerprint all visible chemistry implementation files in the flat BLD directory.
files=sorted(x for x in f.parent.iterdir() if x.is_file() and (x.name.lower().startswith(('hr','rxns_','mech_','gc_cb6r5','nr_cb6r5','ae_cb6r5','degrade','aerosol_chemistry')) and x.suffix.lower() in ('.f','.f90','.nml','.def','.inc')))
if not any(x.name.lower()=='hrsolver.f' for x in files): raise SystemExit('Use flat CMAQ build directory containing hrsolver.F')
h=hashlib.sha256(b'CMAQ-AI-HAP-SUBSTEP-v3\0')
for x in files: h.update(x.name.lower().encode()+b'\0'+x.read_bytes()+b'\0')
solver=f.parent/'hrsolver.F'
solver_original=solver.read_text()
if 'CMAQ_AI_PATCH_' in solver_original: raise SystemExit('Solver already patched')
sig=h.hexdigest()
def one(pattern, replacement):
 global s
 s,n=re.subn(pattern,lambda m: replacement(m) if callable(replacement) else replacement,s,flags=re.M|re.I)
 if n!=1: raise SystemExit(f'Expected one source anchor, found {n}: {pattern}')
def pre(line,content): one(line,lambda m:content+'\n'+m.group(0))
pre(r'^\s{6}INTERFACE\s*$', '''C CMAQ_AI_PATCH_HAP_V3
      INTEGER, SAVE :: AI_MODE = 0
      INTEGER AI_NX, AI_I, AI_NOK, AI_NTOTAL, AI_K
      LOGICAL AI_BATCH
      REAL(8), ALLOCATABLE :: AI_X(:,:), AI_Y(:,:)
      REAL(8), ALLOCATABLE :: AI_TRAJ(:,:,:)
      INTEGER, ALLOCATABLE :: AI_OK(:), AI_ALL_OK(:)
      REAL(8) AI_ERR
      REAL(8) AI_CLOCK0, AI_CLOCK1
      CHARACTER(64), PARAMETER :: AI_SIG =
     &  'SIGNATURE' '''.replace('SIGNATURE',sig).rstrip())
# split signature to fit strict fixed form
s=s.replace("     &  '"+sig+"'", "     &  '"+sig[:32]+"' //\n     &  '"+sig[32:]+"'")
pre(r'^\s{9}LFIRST\s*=\s*\.FALSE\.\s*$', '''         CALL AI_SETUP(NUMB_MECH_SPC,NRXNS,CHEMISTRY_SPC,
     &                 AI_SIG,MYPE,AI_MODE)
         IF (AI_MODE .NE. 0) THEN
#if defined(isam) || defined(sens) || defined(hrstats) || defined(hrdebug) || defined(verbose_isam)
            CALL M3EXIT(PNAME,JDATE,JTIME,
     &        'AI unsupported with ISAM/DDM/debug/stats',XSTAT1)
#endif
            IF (LIRR .OR. ANY(LFLAGIRR)) THEN
               CALL M3EXIT(PNAME,JDATE,JTIME,
     &          'AI unsupported with IRR',XSTAT1)
            END IF
         END IF''')
# Copy the exact local concentration and rate preparation from the installed driver.
load=re.search(r'^c\.\.Load ICs\s*\n(.*?)^\s+IF\(CALL_DEG\)THEN',original,re.M|re.S|re.I)
phys=re.search(r'^c\.\.Set physical quantities\s*\n(.*?^\s*FORALL\( NPH = 1:NRXNS \)RKI\( NPH \) = RKI_SAV\( NCELL, NPH \)[^\n]*)',original,re.M|re.S|re.I)
if not load or not phys: raise SystemExit('Could not isolate native rate preparation')
# Add native degradation routine to the standard, non-ISAM import.
one(r'^      USE DEGRADE_ROUTINES, ONLY : N_REACT, RXTANT_MAP, DEG_LAY, DEG_COL, DEG_ROW,[^\n]*$', lambda m:m.group(0)+'\n     &                              DEGRADE,')
# Preserve native initialization and final upload; ensure current-cell photolysis
# is loaded before INIT_DEGRADE. Do this for every mode of the patched build.
deg=re.search(r'^               IF\(CALL_DEG\)THEN ! INITIALIZE degradation routines\n.*?^               END IF[^\n]*\n',original,re.M|re.S)
if not deg: raise SystemExit('Cannot find native INIT_DEGRADE block')
s=s.replace(deg.group(0),'\n',1)
one(r'^               FORALL\( NPH = 1:NRXNS \)RKI\( NPH \) = RKI_SAV\( NCELL, NPH \)[^\n]*$',lambda m:m.group(0)+'\n'+deg.group(0).rstrip())
pack='''               AI_X(1:NUMB_MECH_SPC,AI_I) = YC(1:NUMB_MECH_SPC)
               AI_X(NUMB_MECH_SPC+1:NUMB_MECH_SPC+NRXNS,AI_I)
     &             = RKI(1:NRXNS)
               AI_X(AI_NX-7:AI_NX,AI_I) = (/ EBI_TMSTEP,
     &             EBI_TMSTEP, REAL(N_EBI_STEPS,8), TEMP(NCELL),
     &             DENSITY(NCELL),ATMPRES(NCELL),H2O(NCELL),
     &             SEAWATER(NCELL) /)'''
pre(r'^\s{6}DO L = 1, NLAYS\s*$', '''      AI_NOK=0
      AI_NTOTAL=0
      AI_ERR=0.0D0
      CALL AI_TIME(AI_CLOCK0)
      AI_NX=NUMB_MECH_SPC+NRXNS+8
      AI_BATCH=AI_MODE .GE. 2 .AND. N_EBI_STEPS .GT. 0
C Bound trajectory memory per rank; oversized batches use EBI.
      AI_BATCH=AI_BATCH .AND. N_EBI_STEPS .LE. 64
      AI_BATCH=AI_BATCH .AND.
     &  8.0D0*NUMB_MECH_SPC*NCOLS*NROWS*N_EBI_STEPS
     &  .LE. 268435456.0D0
      IF (AI_BATCH) THEN
         ALLOCATE(AI_X(AI_NX,NCOLS*NROWS),
     &            AI_Y(NUMB_MECH_SPC,NCOLS*NROWS),
     &            AI_TRAJ(NUMB_MECH_SPC,NCOLS*NROWS,N_EBI_STEPS),
     &            AI_OK(NCOLS*NROWS),AI_ALL_OK(NCOLS*NROWS))
      END IF''')
# prepass per layer before original R loop; unique sequence
one(r'^      DO L = 1, NLAYS\s*\n         DO R = 1, NROWS',lambda m: '''      DO L = 1, NLAYS
         IF (AI_BATCH) THEN
            DO R = 1, NROWS
            DO C = 1, NCOLS
               AI_I=C+(R-1)*NCOLS
'''+load.group(1).rstrip()+'\n'+phys.group(1).rstrip()+'\n'+pack+'''
            END DO
            END DO
            AI_ALL_OK=1
            DO AI_K=1,N_EBI_STEPS
               CALL AI_PREDICT(AI_NX,NUMB_MECH_SPC,NCOLS*NROWS,
     &                         AI_X,AI_Y,AI_OK)
               DO AI_I=1,NCOLS*NROWS
                  IF (AI_OK(AI_I) .NE. 1) AI_ALL_OK(AI_I)=0
                  IF (AI_ALL_OK(AI_I) .EQ. 1) THEN
                     AI_TRAJ(:,AI_I,AI_K)=AI_Y(:,AI_I)
                     AI_X(1:NUMB_MECH_SPC,AI_I)=AI_Y(:,AI_I)
                  END IF
               END DO
            END DO
         END IF
         DO R = 1, NROWS''')
one(r'^\s{15}CALL HRSOLVER\( JDATE, JTIME, C, R, L \)\s*$', '''               IF (AI_MODE .GE. 2) AI_NTOTAL=AI_NTOTAL+1
               AI_I=C+(R-1)*NCOLS
               IF (AI_BATCH) THEN
                  IF (AI_ALL_OK(AI_I) .EQ. 1) AI_NOK=AI_NOK+1
               END IF
               IF (AI_MODE .EQ. 3 .AND. AI_BATCH) THEN
                  IF (AI_ALL_OK(AI_I) .EQ. 1) THEN
C Replay native degradation at every predicted nominal EBI substep.
C Accept a cell only if its complete gas trajectory passed.
                     DO AI_K=1,N_EBI_STEPS
                        YC(1:NUMB_MECH_SPC)=AI_TRAJ(:,AI_I,AI_K)
                        IF (CALL_DEG) THEN
                           DO SPC=1,NUMB_MECH_SPC
                              YCCELL(CGRID_INDEX(SPC))=YC(SPC)
                           END DO
                           CALL DEGRADE(YCCELL,60.0D0*EBI_TMSTEP,
     &                                  JDATE,JTIME)
                        END IF
                     END DO
                  ELSE
                     CALL HRSOLVER(JDATE,JTIME,C,R,L)
                  END IF
               ELSE
                  CALL HRSOLVER(JDATE,JTIME,C,R,L)
               END IF
               IF (AI_MODE .EQ. 2 .AND. AI_BATCH) THEN
                  IF (AI_ALL_OK(AI_I) .EQ. 1) AI_ERR=AI_ERR+
     &              SUM((LOG10(MAX(YC(1:NUMB_MECH_SPC),1.0D-30))
     &              -LOG10(MAX(AI_TRAJ(:,AI_I,N_EBI_STEPS),
     &                         1.0D-30)))**2)
               END IF''')
pre(r'^\s{6}CALL HETCHEM_UPDATE_AERO\( CGRID \)\s*$', '''      IF (ALLOCATED(AI_X)) THEN
         DEALLOCATE(AI_X,AI_Y,AI_TRAJ,AI_OK,AI_ALL_OK)
      END IF
      CALL AI_TIME(AI_CLOCK1)
      IF (AI_MODE .NE. 1) WRITE(LOGDEV,*) 'CMAQ_AI STEP ',
     &  JDATE,JTIME,AI_NOK,AI_NTOTAL,AI_ERR,AI_CLOCK1-AI_CLOCK0
      IF (AI_MODE .EQ. 1) CALL AI_FLUSH''')
# Record successful solver substeps, including reduced adaptive intervals.
driver_patched=s
s=solver_original
pre(r'^      INTEGER CELLNO[^\n]*$', '''C CMAQ_AI_PATCH_HAP_V3
      LOGICAL AI_KEEP
      INTEGER AI_NX
      REAL(8), ALLOCATABLE :: AI_SINGLE(:)''')
pre(r'^ +IF\( LFIRST \) THEN[ \t]*$', '''      CALL AI_TRAIN_SAMPLE(JDATE,JTIME,C+PECOL_OFFSET,
     &                     R+PEROW_OFFSET,L,AI_KEEP)
      IF (AI_KEEP) THEN
         AI_NX=NUMB_MECH_SPC+NRXNS+8
         ALLOCATE(AI_SINGLE(AI_NX))
      END IF''')
pre(r'^ +DTG = 60\.0D0 \* DTC[ \t]*$', '''                 IF (AI_KEEP) THEN
                    AI_SINGLE(1:NUMB_MECH_SPC)=YC0(1:NUMB_MECH_SPC)
                    AI_SINGLE(NUMB_MECH_SPC+1:NUMB_MECH_SPC+NRXNS)
     &                  = RKI_SAV(NCELL,1:NRXNS)
                    AI_SINGLE(AI_NX-7:AI_NX)=(/ DTC,
     &                EBI_TMSTEP,REAL(N_EBI_STEPS,8),TEMP(NCELL),
     &                DENSITY(NCELL),ATMPRES(NCELL),H2O(NCELL),
     &                SEAWATER(NCELL) /)
                    CALL AI_RECORD(AI_NX,NUMB_MECH_SPC,JDATE,JTIME,
     &                C+PECOL_OFFSET,R+PEROW_OFFSET,L,AI_SINGLE,
     &                YC(1:NUMB_MECH_SPC))
                 END IF''')
pre(r'^      RETURN\s*$', '      IF (ALLOCATED(AI_SINGLE)) DEALLOCATE(AI_SINGLE)')
solver_patched=s
for old,new in ((original,driver_patched),(solver_original,solver_patched)):
 oldlines=set(old.splitlines())
 bad=[l for l in new.splitlines() if l not in oldlines and len(l)>72 and not l.startswith(('C','c','#','!'))]
 if bad: raise SystemExit('New fixed-form line too long: '+str(bad))
pairs=((f,original,driver_patched),(solver,solver_original,solver_patched))
if a.apply:
 for target,old,new in pairs:
  if target.with_name(target.name+'.cmaq_ai_original').exists(): raise SystemExit('Backup exists; refusing to overwrite')
  if target.is_symlink(): raise SystemExit('Use copied build files, not symlinks')
 for target,old,new in pairs:
  target.with_name(target.name+'.cmaq_ai_original').write_text(old)
  target.write_text(new)
  print('Patched',target,'source fingerprint',sig)
else:
 for target,old,new in pairs:
  print(''.join(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile=str(target),tofile=str(target)+'.patched')))
