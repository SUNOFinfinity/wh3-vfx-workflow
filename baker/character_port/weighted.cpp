#define NOMINMAX
#include <windows.h>
#include <d3d11.h>
#include <cstdio>
#include <vector>
#include <string>
#include <cmath>
#include <algorithm>
#include <io.h>
#include <fcntl.h>
using namespace std;
using U=unsigned;using B=unsigned char;using V=vector<B>;using SR=ID3D11ShaderResourceView*;using Buf=ID3D11Buffer*;using T=ID3D11Texture2D*;
ID3D11Device* d; ID3D11DeviceContext* c;
#define OK(x) {HRESULT hr=(x);if(FAILED(hr)){fprintf(stderr,"line %d error %08X\n",__LINE__,hr);exit(2);}}
V load(string s){FILE* f=fopen(s.c_str(),"rb");if(!f){puts(s.c_str());exit(5);}fseek(f,0,2);V a(ftell(f));rewind(f);fread(a.data(),1,a.size(),f);fclose(f);return a;}
V get(){U n;if(fread(&n,4,1,stdin)!=1||n>5000000)exit(4);V a(n);if(fread(a.data(),1,n,stdin)!=n)exit(4);return a;}
Buf buf(U n,U t,const void* p=nullptr,U misc=0,U stride=0){
 D3D11_BUFFER_DESC h={n,t?D3D11_USAGE_DEFAULT:D3D11_USAGE_STAGING,t,t?0u:U(D3D11_CPU_ACCESS_READ),misc,stride};D3D11_SUBRESOURCE_DATA a={p};Buf b;OK(d->CreateBuffer(&h,p?&a:nullptr,&b));return b;}
SR srv(ID3D11Resource* r){SR s;OK(d->CreateShaderResourceView(r,nullptr,&s));return s;}
T tex(U x,U y,DXGI_FORMAT f,U t,D3D11_SUBRESOURCE_DATA* a=nullptr,U m=1){
 D3D11_TEXTURE2D_DESC h={x,y,m,1,f,{1,0},t?D3D11_USAGE_DEFAULT:D3D11_USAGE_STAGING,t,t?0u:U(D3D11_CPU_ACCESS_READ)};T q;OK(d->CreateTexture2D(&h,a,&q));return q;}
SR one(float a,float b,float e,float f){float p[]={a,b,e,f};D3D11_SUBRESOURCE_DATA s={p,16};return srv(tex(1,1,DXGI_FORMAT_R32G32B32A32_FLOAT,8,&s));}
SR dds(string s){
 auto a=load(s);if(a.size()<148)exit(12);auto h=(U*)a.data();if(h[7]>13)exit(12);U m=h[7],x=h[4],o=148;vector<D3D11_SUBRESOURCE_DATA> sub(m);
 for(U i=0;i<m;i++){U r=max(1u,x>>2);sub[i]={a.data()+o,16*r};o+=16*r*r;x>>=1;}if(o!=a.size())exit(12);
 return srv(tex(h[4],h[3],DXGI_FORMAT(h[32]),8,sub.data(),m));}
const U W=720,H=1000;
#include "slm.h"
struct Geo{U n,k;Buf v,ib;void init(V a){
 if(a.size()<8)exit(9);n=((U*)a.data())[0];k=((U*)a.data())[1];
 if(n>65535||a.size()!=8+36ull*n+2ull*k)exit(9);
 v=buf(n*36,1,&a[8]);ib=buf(k*2,2,&a[8+36*n]);}
 void bind(){U stride=36,off=0;c->IASetVertexBuffers(0,1,&v,&stride,&off);c->IASetIndexBuffer(ib,DXGI_FORMAT_R16_UINT,0);}
};
int main(){
 _setmode(_fileno(stdin),_O_BINARY);
 OK(D3D11CreateDevice(nullptr,D3D_DRIVER_TYPE_HARDWARE,nullptr,0,nullptr,0,D3D11_SDK_VERSION,&d,nullptr,&c))
 IDXGIDevice* dd;d->QueryInterface(__uuidof(IDXGIDevice),(void**)&dd);IDXGIAdapter* ad;dd->GetAdapter(&ad);DXGI_ADAPTER_DESC desc;ad->GetDesc(&desc);printf("D3D11 %ls\n",desc.Description);
 auto vs=get(),ps=get(),ui=get(),custom=get(),cui=get(),gs=get(),us=get();
 ID3D11PixelShader *newgb,*newui,*shgb,*shui;
 for(auto item:{pair<V*,ID3D11PixelShader**>{&custom,&newgb},{&cui,&newui},{&gs,&shgb},{&us,&shui}}){
   OK(d->CreatePixelShader(item.first->data(),item.first->size(),nullptr,item.second))
 }
 ID3D11VertexShader* vert;ID3D11PixelShader *gb,*pix;
 OK(d->CreateVertexShader(vs.data(),vs.size(),nullptr,&vert));c->VSSetShader(vert,nullptr,0);
 OK(d->CreatePixelShader(ps.data(),ps.size(),nullptr,&gb));OK(d->CreatePixelShader(ui.data(),ui.size(),nullptr,&pix))
 D3D11_INPUT_ELEMENT_DESC l[8]={};U offsets[]={0,8,12,16,20,24,28,32};
 for(U i=0;i<8;i++)l[i]={i==7?"COLOR":"POSITION",i%7,i==0?DXGI_FORMAT_R16G16B16A16_FLOAT:i==4?DXGI_FORMAT_R16G16_FLOAT:DXGI_FORMAT_B8G8R8A8_UNORM,0,offsets[i],D3D11_INPUT_PER_VERTEX_DATA,0};
 ID3D11InputLayout* il;OK(d->CreateInputLayout(l,8,vs.data(),vs.size(),&il));c->IASetInputLayout(il);
 float inst[46]={};for(int i=0;i<3;i++)inst[5*i]=inst[12+5*i]=1;inst[29]=1;
 Buf raw=buf(184,8,inst,D3D11_RESOURCE_MISC_BUFFER_ALLOW_RAW_VIEWS);
 D3D11_SHADER_RESOURCE_VIEW_DESC rv={DXGI_FORMAT_R32_TYPELESS,D3D11_SRV_DIMENSION_BUFFEREX};rv.BufferEx={0,46,1};SR rb;OK(d->CreateShaderResourceView(raw,&rv,&rb))
 c->VSSetShaderResources(2,1,&rb);
 float cam[264]={},zero[264]={},size[4]={1,1,768,1.f/768};for(int i=0;i<4;i++)cam[8+5*i]=cam[40+5*i]=cam[56+5*i]=1;
 Buf cc=buf(sizeof(cam),4,cam);Buf vsb[]={cc,buf(96,4,zero),buf(16,4,size),buf(16,4,zero)};c->VSSetConstantBuffers(0,4,vsb);
 auto poses=load("pose.bin");T anim=tex(768,1,DXGI_FORMAT_R32G32B32A32_FLOAT,8);SR ani=srv(anim);c->VSSetShaderResources(0,1,&ani);
 auto pose=[&](int f){c->UpdateSubresource(anim,0,nullptr,&poses[12288*f],12288,0);};

 U parts=0,totalVertices=0;
 if(fread(&parts,4,1,stdin)!=1||!parts||parts>32)return 15;
 vector<Geo> geo(parts);
 for(U i=0;i<parts;i++){geo[i].init(load("part"+to_string(i)+".bin"));totalVertices+=geo[i].n;}
 int frames=int(poses.size()/12288);if(!frames||poses.size()%12288)exit(10);
 D3D11_SO_DECLARATION_ENTRY decl={0,"TEXCOORD",0,0,3,0};U len=12;ID3D11GeometryShader* so;
 OK(d->CreateGeometryShaderWithStreamOutput(vs.data(),vs.size(),&decl,1,&len,1,D3D11_SO_NO_RASTERIZED_STREAM,nullptr,&so))
 c->GSSetShader(so,nullptr,0);c->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_POINTLIST);
 Buf output=buf(totalVertices*12,16),cpu=buf(totalVertices*12,0);U off=0;FILE* f=fopen("gpu.bin","wb");if(!f)return 20;
 for(int i=0;i<frames;i++){
  pose(i);c->SOSetTargets(1,&output,&off);for(U j=0;j<parts;j++){geo[j].bind();c->Draw(geo[j].n,0);}c->SOSetTargets(0,nullptr,nullptr);c->CopyResource(cpu,output);
  D3D11_MAPPED_SUBRESOURCE map;OK(c->Map(cpu,0,D3D11_MAP_READ,0,&map));fwrite(map.pData,12,totalVertices,f);c->Unmap(cpu,0);
 }fclose(f);puts("stream done");fflush(stdout);c->GSSetShader(nullptr,nullptr,0);

 c->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);

 auto mm=load("m.dds");if(mm.size()<132)exit(13);
 SR black=one(0,0,0,0),nor=dds("n.dds"),mat=one(mm[130]/255.f,mm[129]/255.f,1,1),bc=dds("b.dds");
 float ap[20]={1,1};ap[14]=ap[19]=1;Buf xml=buf(80,8,ap,D3D11_RESOURCE_MISC_BUFFER_STRUCTURED,80);SR pars=srv(xml);
 D3D11_SAMPLER_DESC samp={};samp.Filter=D3D11_FILTER_ANISOTROPIC;samp.MaxAnisotropy=8;samp.AddressU=samp.AddressV=samp.AddressW=D3D11_TEXTURE_ADDRESS_CLAMP;samp.MaxLOD=15;samp.ComparisonFunc=D3D11_COMPARISON_NEVER;
 ID3D11SamplerState* ss;OK(d->CreateSamplerState(&samp,&ss));for(int i=0;i<6;i++)c->PSSetSamplers(i,1,&ss);
 T rt[7]={},ids=tex(W,H,DXGI_FORMAT_R32_UINT,32),stage=tex(W,H,DXGI_FORMAT_R32G32B32A32_FLOAT,0);ID3D11RenderTargetView* rtvs[7]={};OK(d->CreateRenderTargetView(ids,nullptr,&rtvs[6]))
 for(int i=0;i<4;i++){rt[i]=tex(W,H,DXGI_FORMAT_R32G32B32A32_FLOAT,40);OK(d->CreateRenderTargetView(rt[i],nullptr,&rtvs[i]));}
 Slm slm(rt);
 T depth=tex(W,H,DXGI_FORMAT_R32_TYPELESS,64);D3D11_DEPTH_STENCIL_VIEW_DESC dsv={DXGI_FORMAT_D32_FLOAT,D3D11_DSV_DIMENSION_TEXTURE2D};ID3D11DepthStencilView* z;OK(d->CreateDepthStencilView(depth,&dsv,&z));
 D3D11_VIEWPORT vp={0,0,(float)W,(float)H,0,1};c->RSSetViewports(1,&vp);
 D3D11_RASTERIZER_DESC raster={};raster.FillMode=D3D11_FILL_SOLID;raster.CullMode=D3D11_CULL_BACK;raster.FrontCounterClockwise=TRUE;raster.DepthClipEnable=TRUE;
 ID3D11RasterizerState* rs;OK(d->CreateRasterizerState(&raster,&rs));c->RSSetState(rs);
 float lighting[264]={};
 // Neutral cubemap with a cool sky and warmer ground; luminance stipulation, not a battle sky.
 float envbuf[64]={};envbuf[0]=envbuf[61]=1;
 float env[6][4]={{.34f,.39f,.49f,0},{.20f,.2f,.27f,0},{.85f,.91f,1,0},{.065f,.05f,.045f,0},{.24f,.22f,.19f,0},{.24f,.22f,.19f,0}};
 D3D11_TEXTURE2D_DESC e={1,1,1,6,DXGI_FORMAT_R32G32B32A32_FLOAT,{1,0},D3D11_USAGE_DEFAULT,8,0,D3D11_RESOURCE_MISC_TEXTURECUBE};
 D3D11_SUBRESOURCE_DATA faces[6];for(int j=0;j<6;j++)faces[j]={env[j],16,0};T cube;OK(d->CreateTexture2D(&e,faces,&cube))
 D3D11_SHADER_RESOURCE_VIEW_DESC ca={DXGI_FORMAT_R32G32B32A32_FLOAT,D3D11_SRV_DIMENSION_TEXTURECUBEARRAY};ca.TextureCubeArray={0,1,0,1};SR sky;OK(d->CreateShaderResourceView(cube,&ca,&sky))
 Buf light=buf(sizeof(lighting),4,lighting);Buf psb[]={cc,buf(64,4,zero),buf(256,4,envbuf),light,light};c->PSSetConstantBuffers(0,5,psb);

 int filmFlag=0;
 FILE* movie=fopen("slm.rgba","wb"); if(!movie)return 20;
 FILE* film=fopen("ui.rgb","wb");if(!film) return 20;
 auto run=[&](string name,int frame,float cx,float cy,float width,float angle,float sx,float sy,bool gpass,ID3D11PixelShader* shader){
  pose(frame);
  float co=cos(angle),sn=sin(angle),rz=sqrtf(1-sx*sx-sy*sy);
  cam[0]=cx+5*sn;cam[1]=cy;cam[2]=5*co;
  cam[8]=cam[18]=co;cam[10]=-sn;cam[16]=sn;
  cam[40]=2*co/width;cam[42]=-2*sn/width;cam[43]=-cam[40]*cx;
  cam[45]=2.f*W/H/width;cam[47]=-cam[45]*cy;
  cam[48]=-.35f*sn;cam[50]=-.35f*co;cam[51]=.5f;
  memcpy(cam+56,cam+40,64);
  cam[156]=W;cam[157]=H;cam[158]=1.f/W;cam[159]=1.f/H;
  c->UpdateSubresource(cc,0,nullptr,cam,0,0);
  lighting[1]=-sx;lighting[2]=-sy;lighting[3]=-rz;lighting[4]=lighting[5]=lighting[6]=26500.f;
  for(int i=8;i<32;i++)lighting[i]=.28f;
  lighting[75]=1;lighting[116]=1;lighting[51]=1;
  c->UpdateSubresource(light,0,nullptr,lighting,0,0);
  c->ClearDepthStencilView(z,D3D11_CLEAR_DEPTH,1,0);
  float bg[]={.075f,.091f,.132f,0};
  for(auto t:rtvs)if(t)c->ClearRenderTargetView(t,bg);

  c->OMSetRenderTargets(gpass?7:1,rtvs,z);c->PSSetShader(shader,nullptr,0);
  SR res[15]={bc,black,black,mat,nor,pars,nullptr,bc,black,mat,nor,pars};
  if(!gpass){for(int k=0;k<7;k++)res[k]=nullptr;res[1]=sky;}
  if(shader==shui){res[7]=res[8]=res[9]=nullptr;res[10]=bc;res[11]=black;res[12]=mat;res[13]=nor;res[14]=pars;}
  c->PSSetShaderResources(0,15,res);
  for(auto& a:geo){a.bind();c->DrawIndexed(a.k,0,0);}
  c->OMSetRenderTargets(0,nullptr,nullptr);
  if(gpass){
   if(name=="reel"){
    slm.draw(cam,depth,stage,filmFlag==4?5:filmFlag==3?4:filmFlag==2?3:0,"",movie);
    c->CopyResource(stage,rt[2]);D3D11_MAPPED_SUBRESOURCE map;
    OK(c->Map(stage,0,D3D11_MAP_READ,0,&map))
    for(int j=0;j<H;j++){
     B line[W];auto row=(float*)((B*)map.pData+j*map.RowPitch);
     for(int x=0;x<W;x++)line[x]=row[x*4+3]>0;
     fwrite(line,1,W,movie);
    }
    c->Unmap(stage,0);return;
   }
   slm.draw(cam,depth,stage,0,name+"key.raw");
   if(name[0]=='0')slm.draw(cam,depth,stage,3,name+"battle.raw");
   if(name[0]=='0')slm.draw(cam,depth,stage,4,name+"oblique.raw");
   if(name[0]=='0')slm.draw(cam,depth,stage,5,name+"sunlit.raw");
   if(name[0]=='0')for(int i:{1,2})slm.draw(cam,depth,stage,i,name+(i==1?"side.raw":"map.raw"));
  }
  for(int j=0;j<(gpass?4:1);j++){
   c->CopyResource(stage,rt[j]);D3D11_MAPPED_SUBRESOURCE map;OK(c->Map(stage,0,D3D11_MAP_READ,0,&map));
   if(name=="flow"){
   vector<B> line(W*3);for(int y=0;y<H;y++){auto row=(float*)((B*)map.pData+map.RowPitch*y);
    for(int i=0;i<W;i++)for(int j=0;j<3;j++){float x=std::max(row[i*4+j],0.f);if(x>.6)x=.6+.4*(1-exp(-2.5*(x-.6)));float s=x<=.0031308f?12.92f*x:1.055f*powf(x,1.f/2.4f)-.055f;line[i*3+j]=(B)std::clamp(int(s*255.f+.5f),0,255);}
    fwrite(line.data(),1,line.size(),film);}
    c->Unmap(stage,0);continue;}
   string file=name+to_string(j)+".raw";FILE* o=fopen(file.c_str(),"wb");if(!o)exit(20);int cnt=0;float peak=0;double total=0;
   for(U y=0;y<H;y++){
    float* row=(float*)((B*)map.pData+map.RowPitch*y);
    fwrite(row,16,W,o);
    for(int x=0;x<W;x++)if(row[x*4+3]!=0){cnt++;peak=max(peak,row[x*4]);total+=row[x*4];}
   }
   fclose(o);c->Unmap(stage,0);printf("%s n=%d max=%.4f avg=%.4f\n",file.c_str(),cnt,peak,total/max(1,cnt));
  }
 };

 float x,y,width,dx,dy,dw;
 if(scanf("%f%f%f%f%f%f%d",&x,&y,&width,&dx,&dy,&dw,&filmFlag)!=7) return 14;
 for(int scene=0;scene<5;scene++){
   int f=scene==3?frames/2:0;
   float cx=scene==2?dx:x,cy=scene==2?dy:y,w=scene==2?dw:width;
   float yaw=scene==4?-.87f:scene==3?.97f:0, lx=scene==1?.83f:-.45f,ly=scene==1?.42f:.68f;
   for(int k=0;k<2;k++){
     string name=to_string(scene)+(k?"_new":"_stock");
     if(scene!=1)run(name+"_g",f,cx,cy,w,yaw,lx,ly,true,k?(scene==3?shgb:newgb):gb);
     run(name+"_u",f,cx,cy,w,yaw,lx,ly,false,k?(scene==3?shui:newui):pix);
   }
 }
 if(filmFlag)for(int f=0;f<frames;f++){
   float a=6.2831853f*f/frames;
   run("reel",f,x,y,width,.82f*sinf(a),-.7f*cosf(a),.56f,true,newgb);
   run("flow",f,x,y,width,.82f*sinf(a),-.7f*cosf(a),.56f,false,newui);
 }
 fclose(film);fclose(movie);
}
