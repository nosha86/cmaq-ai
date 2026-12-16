module degrade_routines
 implicit none
 integer,parameter::N_REACT=1,RXTANT_MAP(1)=[4]
 integer::DEG_LAY,DEG_COL,DEG_ROW,n_degrade=0
 real(8)::hap,oldrad
 contains
 subroutine FIND_DEGRADED
 end subroutine
 subroutine INIT_DEGRADE(c,photo)
 real(8)::c(:),photo
 if(abs(photo-1.d0)>1d-10)stop 7
 hap=c(4);oldrad=c(1)
 end subroutine
 subroutine DEGRADE(c,dt,jd,jt)
 real(8)::c(:),dt
 integer::jd,jt
 hap=hap*exp(-0.01d0*dt*(oldrad+c(1))/2)
 oldrad=c(1);n_degrade=n_degrade+1
 end subroutine
 subroutine FINAL_DEGRADE(c)
 real(8)::c(:)
 c(4)=hap
 end subroutine
end module
module mock_state
 implicit none
 integer,parameter:: NCOLS=2,NROWS=2,NLAYS=1,NUMB_MECH_SPC=3,NRXNS=2,XSTAT1=1,MYPE=0,LOGDEV=6
 integer:: NCELL,N_EBI_IT,PECOL_OFFSET=0,PEROW_OFFSET=0,N_EBI_STEPS=2,N_SOLVES=0
 integer:: CGRID_INDEX(3)=[1,2,3]
 character(16):: MECHNAME='CB6R5_AE7_AQ',CHEMISTRY_SPC(3)=[character(16)::'NO','NO2','O3']
 logical::CALL_DEG=.true.,LIRR=.false.,CALL_IRR=.false.,LFLAGIRR(2,2,1)=.false.,CONVERT_CONC(3)=.false.
 real::DENS(2,2,1)=1.
 real(8)::YC(3),YC0(3),YCCELL(4),RKI(2),RKI_SAV(1,2),TEMP(1),DENSITY(1),ATMPRES(1),H2O(1),SEAWATER(1),RJIN(1)=0.
 real(8)::CHEMSTEP=2.,EBI_TMSTEP=1.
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
 use degrade_routines,only:n_degrade
 implicit none
 interface
  subroutine chem(g,jd,jt,ts)
   real,pointer::g(:,:,:,:)
   integer::jd,jt,ts(3)
  end subroutine
 end interface
 real,pointer::g(:,:,:,:)
 real(8)::expected
 character(20)::mode
 integer::n_expect
 allocate(g(2,2,1,4));g=1.
 call chem(g,2025001,10000,[0,100,0])
 expected=exp(-0.6d0*((1d0+0.9d0)/2+(0.9d0+0.81d0)/2))
 call get_environment_variable('MOCK_EXPECT_SOLVES',mode)
 read(mode,*)n_expect
 if(n_solves/=n_expect)stop 8
 if(n_degrade/=8)stop 9
 if(any(abs(g(:,:,:,1)-0.81)>2e-6))stop 3
 if(any(abs(g(:,:,:,4)-expected)>2e-6))stop 4
 print *, 'MOCK HAP DRIVER PASS',n_solves,n_degrade,g(1,1,1,4)
end program
