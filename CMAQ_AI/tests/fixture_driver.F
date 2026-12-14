C Mock fixture: shape of the actual CB6R5HAP driver and native HAP path.
      SUBROUTINE CHEM(CGRID,JDATE,JTIME,TSTEP)
      USE MOCK_STATE
      USE DEGRADE_ROUTINES, ONLY : N_REACT, RXTANT_MAP, DEG_LAY, DEG_COL, DEG_ROW,
     &                              FIND_DEGRADED, INIT_DEGRADE, FINAL_DEGRADE
      IMPLICIT NONE
      REAL, POINTER :: CGRID(:,:,:,:)
      INTEGER JDATE,JTIME,TSTEP(3),C,R,L,SPC,S,NPH
      REAL INV_DENS
      LOGICAL LSUNLIGHT
      LOGICAL,SAVE :: LFIRST=.TRUE.
      CHARACTER(16) PNAME
      INTERFACE
        SUBROUTINE HRSOLVER(JDATE,JTIME,C,R,L)
        INTEGER JDATE,JTIME,C,R,L
        END SUBROUTINE
      END INTERFACE
      PNAME='MOCK'
      IF (LFIRST) THEN
         IF( MECHNAME .NE. 'CB6R5_AE7_AQ' ) STOP 1
         LFIRST = .FALSE.
      END IF
      NCELL = 1
      DO L = 1, NLAYS
         DO R = 1, NROWS
            DO C = 1, NCOLS
               CALL_IRR = LFLAGIRR( C,R,L )
c..Load ICs
               INV_DENS = 1.0 / DENS( C,R,L )
               DO SPC = 1, NUMB_MECH_SPC
                  S = CGRID_INDEX( SPC )
                  IF( CONVERT_CONC( SPC ) )THEN
                     YC(SPC)=REAL(INV_DENS*CGRID(C,R,L,S),8)
                  ELSE
                     YC(SPC)=REAL(CGRID(C,R,L,S),8)
                  END IF
               END DO
               IF(CALL_DEG)THEN ! INITIALIZE degradation routines
                  YCCELL=REAL(CGRID(C,R,L,:),8)
                  CALL INIT_DEGRADE(YCCELL,RJIN(1))
               END IF
c..Set physical quantities
               TEMP(NCELL)=1.0D0
               DENSITY(NCELL)=1.0D0
               ATMPRES(NCELL)=1.0D0
               H2O(NCELL)=1.0D0
               SEAWATER(NCELL)=1.0D0
               RJIN(1)=1.0D0
               RKI_SAV(NCELL,:)=1.0D0
               FORALL( NPH = 1:NRXNS )RKI( NPH ) = RKI_SAV( NCELL, NPH )
               N_EBI_IT = 0
               CALL HRSOLVER( JDATE, JTIME, C, R, L )
               DO SPC=1,NUMB_MECH_SPC
                  CGRID(C,R,L,SPC)=REAL(YC(SPC))
               END DO
               IF(CALL_DEG)THEN
                  CALL FINAL_DEGRADE(YCCELL)
                  CGRID(C,R,L,4)=REAL(YCCELL(4))
               END IF
            END DO
         END DO
      END DO
      CALL HETCHEM_UPDATE_AERO( CGRID )
      END
