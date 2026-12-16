! Compile with the SAME Fortran compiler and integer/real ABI as CCTM.
module ai_state
 use iso_c_binding
 implicit none
 integer :: mode=0, stride=1000, unitno=0
 integer :: ns0=0,nx0=0
 interface
   integer(c_int) function load_model(path,sig,names,ns,nx) bind(C,name='cmaq_ai_load')
     import
     character(c_char) :: path(*),sig(*),names(*)
     integer(c_int),value :: ns,nx
   end function
   subroutine infer(nx,ns,n,x,y,ok) bind(C,name='cmaq_ai_predict')
     import
     integer(c_int),value :: nx,ns,n
     real(c_double) :: x(nx,n),y(ns,n)
     integer(c_int) :: ok(n)
   end subroutine
 end interface
contains
 subroutine die(text)
   character(*) :: text
   write(*,*) 'CMAQ_AI ERROR: ',text
   error stop 1
 end subroutine
end module

subroutine ai_setup(ns,nr,names,sig,rank,outmode)
 use ai_state
 implicit none
 integer,intent(in) :: ns,nr,rank
 character(*),intent(in) :: names(ns),sig
 integer,intent(out) :: outmode
 character(4096) :: path,buf
 character(32) :: rankstr
 character(kind=c_char,len=:),allocatable :: packed
 integer :: i,ios,stat,meta
 call get_environment_variable('CMAQ_AI_MODE',buf,status=stat)
 if(stat/=0) buf='ORIGINAL'
 select case(trim(buf))
 case('','ORIGINAL'); mode=0
 case('TRAIN'); mode=1
 case('SHADOW'); mode=2
 case('AI'); mode=3
 case default; call die('Unknown CMAQ_AI_MODE')
 end select
 outmode=mode
 if(mode==0)return
 ns0=ns; nx0=ns+nr+8
 packed=''
 do i=1,ns
   if(len_trim(names(i))>16)call die('Species name exceeds schema width')
   packed=packed//trim(names(i))//repeat(' ',16-len_trim(names(i)))
 end do
 if(mode==1)then
   call get_environment_variable('CMAQ_AI_STRIDE',buf,status=stat)
   if(stat==0)then
      read(buf,*,iostat=ios)stride
      if(ios/=0.or.stride<1)call die('Invalid sampling stride')
   end if
   call get_environment_variable('CMAQ_AI_DATA',path,status=stat)
   if(stat/=0.or.len_trim(path)==0)call die('Set CMAQ_AI_DATA to existing unique run directory')
   write(rankstr,'(I8.8)')rank
   open(newunit=meta,file=trim(path)//'/rank_'//trim(rankstr)//'.schema',status='new',iostat=ios)
   if(ios/=0)call die('Cannot create schema; use empty run directory')
   write(meta,'(A)')trim(sig)
   write(meta,*)ns,nr,8
   do i=1,ns
     write(meta,'(A)')trim(names(i))
   end do
   close(meta)
   open(newunit=unitno,file=trim(path)//'/rank_'//trim(rankstr)//'.bin',status='new', &
        access='stream',form='unformatted',iostat=ios)
   if(ios/=0)call die('Cannot create training file')
 else
   call get_environment_variable('CMAQ_AI_MODEL',path,status=stat)
   if(stat/=0.or.len_trim(path)==0)call die('Set CMAQ_AI_MODEL')
   if(load_model(trim(path)//c_null_char,trim(sig)//c_null_char,packed, &
        int(ns,c_int),int(nx0,c_int))/=0)call die('Model load/schema failed')
 end if
 write(*,*) 'CMAQ_AI mode/rank/species/features/stride ',mode,rank,ns,nx0,stride
end subroutine

subroutine ai_sample(jd,jt,c,r,l,keep)
 use ai_state
 implicit none
 integer,intent(in)::jd,jt,c,r,l
 logical,intent(out)::keep
 integer(c_int64_t):: k
 ! Deterministic spatial/time hash, independent of MPI decomposition.
 k=modulo(int(jd,c_int64_t)*1000003_c_int64_t+int(jt,c_int64_t)*9176_c_int64_t+ &
   int(c,c_int64_t)*73856093_c_int64_t+int(r,c_int64_t)*19349663_c_int64_t+ &
   int(l,c_int64_t)*83492791_c_int64_t,2147483647_c_int64_t)
 k=modulo(k*48271_c_int64_t,2147483647_c_int64_t)
 keep=modulo(k,int(stride,c_int64_t))==0
end subroutine

subroutine ai_record(nx,ns,jd,jt,c,r,l,x,y)
 use ai_state
 implicit none
 integer,intent(in):: nx,ns,jd,jt,c,r,l
 real(c_double),intent(in):: x(nx),y(ns)
 integer::ios
 write(unitno,iostat=ios)int([jd,jt,c,r,l],c_int32_t),x,y
 if(ios/=0)call die('Training write failed')
end subroutine

subroutine ai_flush
 use ai_state
 implicit none
 if(mode==1)flush(unitno)
end subroutine

subroutine ai_predict(nx,ns,n,x,y,ok)
 use ai_state
 implicit none
 integer,intent(in)::nx,ns,n
 real(c_double),intent(in)::x(nx,n)
 real(c_double),intent(out)::y(ns,n)
 integer(c_int),intent(out)::ok(n)
 call infer(int(nx,c_int),int(ns,c_int),int(n,c_int),x,y,ok)
end subroutine

subroutine ai_time(t)
 use iso_fortran_env,only:int64,real64
 implicit none
 real(real64),intent(out)::t
 integer(int64)::count,rate
 call system_clock(count,rate)
 t=real(count,real64)/max(1_int64,rate)
end subroutine

! Select a whole cell trajectory; record every accepted EBI substep.
subroutine ai_train_sample(jd,jt,c,r,l,keep)
 use ai_state, only: mode
 implicit none
 integer,intent(in)::jd,jt,c,r,l
 logical,intent(out)::keep
 keep=.false.
 if(mode==1)call ai_sample(jd,jt,c,r,l,keep)
end subroutine
