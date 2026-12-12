#!/usr/bin/env python3
"""Fail-closed patch for the EPA 5.4 CB6R5 EBI driver. Apply to a COPY of BLD."""
import argparse, hashlib, pathlib, re, difflib
p=argparse.ArgumentParser(); p.add_argument('driver',type=pathlib.Path); p.add_argument('--apply',action='store_true'); a=p.parse_args()
f=a.driver; s=f.read_text(); original=s
if 'CMAQ_AI_PATCH_V1' in s: raise SystemExit('Already patched; restore backup first.')
if not re.search(r"MECHNAME\s*\.NE\.\s*'CB6R5_AE7_AQ'",s,re.I): raise SystemExit('Not the supported CB6R5 driver')
# Fingerprint all visible chemistry implementation files in the flat BLD directory.
files=sorted(x for x in f.parent.iterdir() if x.is_file() and (x.name.lower().startswith(('hr','rxns_','mech_','gc_cb6r5','nr_cb6r5','ae_cb6r5','degrade','aerosol_chemistry')) and x.suffix.lower() in ('.f','.f90','.nml','.def','.inc')))
if not any(x.name.lower()=='hrsolver.f' for x in files): raise SystemExit('Use flat CMAQ build directory containing hrsolver.F')
h=hashlib.sha256()
for x in files: h.update(x.name.lower().encode()+b'\0'+x.read_bytes()+b'\0')
sig=h.hexdigest()
def one(pattern, replacement):
 global s
 s,n=re.subn(pattern,lambda m: replacement(m) if callable(replacement) else replacement,s,flags=re.M|re.I)
 if n!=1: raise SystemExit(f'Expected one source anchor, found {n}: {pattern}')
def pre(line,content): one(line,lambda m:content+'\n'+m.group(0))
pre(r'^\s{6}INTERFACE\s*$', '''C CMAQ_AI_PATCH_V1
      INTEGER, SAVE :: AI_MODE = 0
      INTEGER AI_NX, AI_I, AI_NOK, AI_NTOTAL
      LOGICAL AI_KEEP
      REAL(8), ALLOCATABLE :: AI_X(:,:), AI_Y(:,:)
      REAL(8), ALLOCATABLE :: AI_SINGLE(:)
      INTEGER, ALLOCATABLE :: AI_OK(:)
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
            IF (CALL_DEG .OR. LIRR .OR. ANY(LFLAGIRR)) THEN
               CALL M3EXIT(PNAME,JDATE,JTIME,
     &          'AI unsupported with DEGRADE or IRR',XSTAT1)
            END IF
         END IF''')
# Copy the exact local concentration and rate preparation from the installed driver.
load=re.search(r'^c\.\.Load ICs\s*\n(.*?)^\s+IF\(CALL_DEG\)THEN',original,re.M|re.S|re.I)
phys=re.search(r'^c\.\.Set physical quantities\s*\n(.*?^\s*FORALL\( NPH = 1:NRXNS \)RKI\( NPH \) = RKI_SAV\( NCELL, NPH \)[^\n]*)',original,re.M|re.S|re.I)
if not load or not phys: raise SystemExit('Could not isolate native rate preparation')
# In fixed form, preserve original source lines. Only duplicate safe, non-degrade preparation.
pack='''               AI_X(1:NUMB_MECH_SPC,AI_I) = YC(1:NUMB_MECH_SPC)
               AI_X(NUMB_MECH_SPC+1:NUMB_MECH_SPC+NRXNS,AI_I)
     &             = RKI(1:NRXNS)
               AI_X(AI_NX-7:AI_NX,AI_I) = (/ CHEMSTEP,
     &             EBI_TMSTEP, REAL(N_EBI_STEPS,8), TEMP(NCELL),
     &             DENSITY(NCELL),ATMPRES(NCELL),H2O(NCELL),
     &             SEAWATER(NCELL) /)'''
pre(r'^\s{6}DO L = 1, NLAYS\s*$', '''      AI_NOK=0
      AI_NTOTAL=0
      AI_ERR=0.0D0
      CALL AI_TIME(AI_CLOCK0)
      AI_NX=NUMB_MECH_SPC+NRXNS+8
      IF (AI_MODE .EQ. 1) ALLOCATE(AI_SINGLE(AI_NX))
      IF (AI_MODE .GE. 2) THEN
         ALLOCATE(AI_X(AI_NX,NCOLS*NROWS),
     &            AI_Y(NUMB_MECH_SPC,NCOLS*NROWS),
     &            AI_OK(NCOLS*NROWS))
      END IF''')
# prepass per layer before original R loop; unique sequence
one(r'^      DO L = 1, NLAYS\s*\n         DO R = 1, NROWS',lambda m: '''      DO L = 1, NLAYS
         IF (AI_MODE .GE. 2) THEN
            DO R = 1, NROWS
            DO C = 1, NCOLS
               AI_I=C+(R-1)*NCOLS
'''+load.group(1).rstrip()+'\n'+phys.group(1).rstrip()+'\n'+pack+'''
            END DO
            END DO
            CALL AI_PREDICT(AI_NX,NUMB_MECH_SPC,NCOLS*NROWS,
     &                      AI_X,AI_Y,AI_OK)
         END IF
         DO R = 1, NROWS''')
one(r'^\s{15}CALL HRSOLVER\( JDATE, JTIME, C, R, L \)\s*$', '''               AI_KEEP=.FALSE.
               IF (AI_MODE .EQ. 1) THEN
                  CALL AI_SAMPLE(JDATE,JTIME,C+PECOL_OFFSET,
     &                  R+PEROW_OFFSET,L,AI_KEEP)
                  IF (AI_KEEP) THEN
                     AI_SINGLE(1:NUMB_MECH_SPC)=YC(1:NUMB_MECH_SPC)
                     AI_SINGLE(NUMB_MECH_SPC+1:NUMB_MECH_SPC+NRXNS)
     &                   = RKI(1:NRXNS)
                     AI_SINGLE(AI_NX-7:AI_NX)=(/ CHEMSTEP,
     &                 EBI_TMSTEP,REAL(N_EBI_STEPS,8),TEMP(NCELL),
     &                 DENSITY(NCELL),ATMPRES(NCELL),H2O(NCELL),
     &                 SEAWATER(NCELL) /)
                  END IF
               END IF
               IF (AI_MODE .GE. 2) THEN
                  AI_I=C+(R-1)*NCOLS
                  AI_NTOTAL=AI_NTOTAL+1
                  IF (AI_OK(AI_I) .EQ. 1) AI_NOK=AI_NOK+1
               END IF
               IF (AI_MODE .EQ. 3) THEN
                  IF (AI_OK(AI_I) .EQ. 1) THEN
                     YC(1:NUMB_MECH_SPC)=AI_Y(:,AI_I)
                  ELSE
                     CALL HRSOLVER(JDATE,JTIME,C,R,L)
                  END IF
               ELSE
                  CALL HRSOLVER(JDATE,JTIME,C,R,L)
               END IF
               IF (AI_KEEP) CALL AI_RECORD(AI_NX,NUMB_MECH_SPC,
     &           JDATE,JTIME,C+PECOL_OFFSET,R+PEROW_OFFSET,L,
     &           AI_SINGLE,YC(1:NUMB_MECH_SPC))
               IF (AI_MODE .EQ. 2) THEN
                  IF (AI_OK(AI_I) .EQ. 1) AI_ERR=AI_ERR+
     &              SUM((LOG10(MAX(YC(1:NUMB_MECH_SPC),1.0D-30))
     &              -LOG10(MAX(AI_Y(:,AI_I),1.0D-30)))**2)
               END IF''')
pre(r'^\s{6}CALL HETCHEM_UPDATE_AERO\( CGRID \)\s*$', '''      IF (ALLOCATED(AI_X)) DEALLOCATE(AI_X,AI_Y,AI_OK)
      IF (ALLOCATED(AI_SINGLE)) DEALLOCATE(AI_SINGLE)
      CALL AI_TIME(AI_CLOCK1)
      IF (AI_MODE .NE. 1) WRITE(LOGDEV,*) 'CMAQ_AI STEP ',
     &  JDATE,JTIME,AI_NOK,AI_NTOTAL,AI_ERR,AI_CLOCK1-AI_CLOCK0
      IF (AI_MODE .EQ. 1) CALL AI_FLUSH''')
# Verify generated fixed-form code, excluding unchanged and duplicated original lines.
origlines=set(original.splitlines()); bad=[l for l in s.splitlines() if l not in origlines and len(l)>72 and not l.startswith(('C','c','#','!'))]
if bad: raise SystemExit('New fixed-form line too long: '+str(bad))
if a.apply:
 backup=f.with_name(f.name+'.cmaq_ai_original');
 if backup.exists(): raise SystemExit('Backup exists; refusing to overwrite')
 backup.write_text(original); f.write_text(s); print('Patched',f,'source fingerprint',sig)
else: print(''.join(difflib.unified_diff(original.splitlines(True),s.splitlines(True),fromfile=str(f),tofile=str(f)+'.patched')))
