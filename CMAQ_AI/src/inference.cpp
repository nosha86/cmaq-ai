// Native CPU inference: no Python or LibTorch dependency in CCTM.
#include <cblas.h>
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <stdexcept>
#include <string>
#include <vector>
#include <memory>
struct Layer {int in,out; std::vector<float>w,b;};
struct Model {
 int ns,nx,width,blocks; std::vector<float> scale,mean,sd,lo,hi,delta,yhi;
 std::vector<Layer> layers;
};
static std::unique_ptr<Model> model;
static void read(std::ifstream& f,void*p,size_t n){if(!f.read((char*)p,n))throw std::runtime_error("truncated model");}
static int integer(std::ifstream&f){int32_t v;read(f,&v,4);return v;}
static std::vector<float> vec(std::ifstream&f,size_t n){std::vector<float>v(n);read(f,v.data(),n*4);for(float a:v)if(!std::isfinite(a))throw std::runtime_error("nonfinite weights");return v;}
static Layer layer(std::ifstream&f,int in,int out){return {in,out,vec(f,size_t(in)*out),vec(f,out)};}
extern "C" int cmaq_ai_load(const char*path,const char*sig,const char*names,int ns,int nx){
 try {
  model.reset(); auto m=std::make_unique<Model>(); std::ifstream f(path,std::ios::binary);
  char magic[8],finger[64];read(f,magic,8);if(memcmp(magic,"CMAQAI01",8))throw std::runtime_error("bad magic");
  m->ns=integer(f);m->nx=integer(f);m->width=integer(f);m->blocks=integer(f);
  if(m->ns!=ns||m->nx!=nx||ns<1||nx<ns||nx>20000||m->width<1||m->width>2048||m->blocks<0||m->blocks>16)throw std::runtime_error("model dimensions mismatch");
  read(f,finger,64);if(strlen(sig)!=64||memcmp(finger,sig,64))throw std::runtime_error("source fingerprint mismatch");
  std::vector<char> sp(ns*16);read(f,sp.data(),sp.size());if(memcmp(sp.data(),names,sp.size()))throw std::runtime_error("species order mismatch");
  m->scale=vec(f,nx);m->mean=vec(f,nx);m->sd=vec(f,nx);m->lo=vec(f,nx);m->hi=vec(f,nx);m->delta=vec(f,ns);m->yhi=vec(f,ns);
  for(int j=0;j<nx;j++)if(m->scale[j]<=0||m->sd[j]<=0||m->lo[j]>m->hi[j])throw std::runtime_error("invalid transform");
  for(float a:m->delta)if(a<=0)throw std::runtime_error("invalid delta scale");
  m->layers.push_back(layer(f,nx,m->width));for(int i=0;i<2*m->blocks;i++)m->layers.push_back(layer(f,m->width,m->width));m->layers.push_back(layer(f,m->width,ns));
  if(f.peek()!=EOF)throw std::runtime_error("trailing model bytes");model=std::move(m);return 0;
 }catch(const std::exception&e){fprintf(stderr,"CMAQ_AI load: %s\n",e.what());return 1;}
}
static void dense(const Layer&l,const std::vector<float>&x,std::vector<float>&y,int n){
 y.resize(size_t(n)*l.out);
 cblas_sgemm(CblasRowMajor,CblasNoTrans,CblasTrans,n,l.out,l.in,1.f,x.data(),l.in,l.w.data(),l.in,0.f,y.data(),l.out);
 for(int i=0;i<n;i++)for(int j=0;j<l.out;j++)y[size_t(i)*l.out+j]+=l.b[j];
}
static void relu(std::vector<float>&x){for(auto&a:x)a=std::max(0.f,a);}
extern "C" void cmaq_ai_predict(int nx,int ns,int n,const double*x,double*y,int*ok){
 std::fill(ok,ok+n,0);std::fill(y,y+size_t(n)*ns,0.0);
 if(!model||nx!=model->nx||ns!=model->ns||n<1)return;
 try {
  const Model&m=*model; const int chunk=1024;
  for(int start=0;start<n;start+=chunk){
   int end=std::min(n,start+chunk);std::vector<float> z,base;std::vector<int> ids;
   z.reserve(size_t(end-start)*nx);base.reserve(size_t(end-start)*ns);
   std::vector<float> temp(nx);
   for(int i=start;i<end;i++){
    bool valid=true;
    for(int j=0;j<nx;j++){
     double v=x[size_t(i)*nx+j];double t=std::asinh(v/m.scale[j]);
     double tol=0.02*(m.hi[j]-m.lo[j])+1.e-5;
     if(!std::isfinite(t)||(j<ns&&v<0)||t<m.lo[j]-tol||t>m.hi[j]+tol){valid=false;break;}
     temp[j]=float(t);
    }
    if(!valid)continue;ids.push_back(i);
    for(int j=0;j<ns;j++)base.push_back(temp[j]);
    for(int j=0;j<nx;j++)z.push_back((temp[j]-m.mean[j])/m.sd[j]);
   }
   int b=ids.size();if(!b)continue;
   std::vector<float> h,a,d,p;dense(m.layers[0],z,h,b);relu(h);
   for(int k=0;k<m.blocks;k++){dense(m.layers[1+2*k],h,a,b);relu(a);dense(m.layers[2+2*k],a,d,b);for(size_t j=0;j<h.size();j++)h[j]=std::max(0.f,h[j]+d[j]);}
   dense(m.layers.back(),h,p,b);
   for(int i=0;i<b;i++){
    bool valid=true;int row=ids[i];
    for(int j=0;j<ns;j++){
     float q=base[size_t(i)*ns+j]+p[size_t(i)*ns+j]*m.delta[j];
     if(!std::isfinite(q)||q>m.yhi[j]+0.02f*m.yhi[j]+1.e-5f||q < -0.05f){valid=false;break;}
     double v=std::sinh(double(std::max(0.f,q)))*m.scale[j];
     if(!std::isfinite(v)||(v>1000.0&&x[size_t(row)*nx+j]<=1000.0)){valid=false;break;}
     y[size_t(row)*ns+j]=v;
    }
    if(valid)ok[row]=1;
   }
  }
 }catch(const std::exception&e){fprintf(stderr,"CMAQ_AI inference fallback: %s\n",e.what());std::fill(ok,ok+n,0);}
}
