module mock_state
 implicit none
 integer,parameter:: NCOLS=2,NROWS=2,NLAYS=1,NUMB_MECH_SPC=3,NRXNS=2,XSTAT1=1,MYPE=0,LOGDEV=6
 integer:: NCELL,N_EBI_IT,PECOL_OFFSET=0,PEROW_OFFSET=0,N_EBI_STEPS=1
 integer:: CGRID_INDEX(3)=[1,2,3]
 character(16):: MECHNAME='CB6R5_AE7_AQ',CHEMISTRY_SPC(3)=[character(16)::'NO','NO2','O3']
 logical::CALL_DEG=.false.,LIRR=.false.,CALL_IRR=.false.,LFLAGIRR(2,2,1)=.false.,CONVERT_CONC(3)=.false.
 real::DENS(2,2,1)=1.
 real(8)::YC(3),RKI(2),RKI_SAV(1,2),TEMP(1),DENSITY(1),ATMPRES(1),H2O(1),SEAWATER(1)
 real(8)::CHEMSTEP=1.,EBI_TMSTEP=1.
 contains
 subroutine M3EXIT(p,d,t,m,s)
 character(*) p,m
 integer d,t,s
 print *,p,d,t,m,s
 stop 1
 end subroutine
 subroutine HETCHEM_UPDATE_AERO(g)
 real,pointer::g(:,:,:,:)
 end subroutine
end module
program mock
 use mock_state
 implicit none
 interface
  subroutine chem(g,jd,jt,ts)
   real,pointer::g(:,:,:,:)
   integer::jd,jt,ts(3)
  end subroutine
 end interface
 real,pointer::g(:,:,:,:)
 allocate(g(2,2,1,3));g=1.
 call chem(g,2025001,10000,[0,100,0])
 if(any(abs(g(:,:,:,1)-0.9)>1e-6))stop 3
 print *, 'MOCK DRIVER PASS'
end program
