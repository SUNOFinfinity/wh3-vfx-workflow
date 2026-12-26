// Local L2 renderer: replay the installed WH3 standard lighting PS on these exact MRTs.
// The deferred context restores the original pipeline (including skinning and selection).
#include <DirectXMath.h>
#include <d3dcompiler.h>
#pragma comment(lib,"d3dcompiler.lib")
struct Slm {
 ID3D11DeviceContext* dc;
 ID3D11VertexShader* vs; ID3D11PixelShader* ps;
 ID3D11RenderTargetView* target;
 ID3D11SamplerState* sampler;
 T lit,sceneZ;
 SR resources[14]={};
 Buf constants[6];
 float weather[120]={},battle[120]={},oblique[120]={},sunlit[120]={};

 Slm(T* rt){
  OK(d->CreateDeferredContext(0,&dc))
  const char* src="float4 main(uint v:SV_VertexID):SV_Position{return float4(v==1?3:-1,v==2?-3:1,0,1);}";
  ID3DBlob* b=nullptr;
  OK(D3DCompile(src,strlen(src),nullptr,nullptr,nullptr,"main","vs_5_0",0,0,&b,nullptr))
  OK(d->CreateVertexShader(b->GetBufferPointer(),b->GetBufferSize(),nullptr,&vs))
  b->Release();
  auto code=load("slm.dxbc");
  OK(d->CreatePixelShader(code.data(),code.size(),nullptr,&ps))
  auto setting=load("weather.bin"); if(setting.size()!=sizeof(weather))exit(35);
  memcpy(weather,setting.data(),sizeof(weather));
  if(FILE* f=fopen("battle.bin","rb")){
   if(fread(battle,1,sizeof(battle),f)!=sizeof(battle)||fgetc(f)!=EOF)exit(39);
   fclose(f);
  }
  if(FILE* f=fopen("oblique.bin","rb")){
   if(fread(oblique,1,sizeof(oblique),f)!=sizeof(oblique)||fgetc(f)!=EOF)exit(39);
   fclose(f);
  }
  if(FILE* f=fopen("sunlit.bin","rb")){
   if(fread(sunlit,1,sizeof(sunlit),f)!=sizeof(sunlit)||fgetc(f)!=EOF)exit(39);
   fclose(f);
  }
  auto hdr=load("sky.dds");
  if(hdr.size()!=67108976 || ((U*)hdr.data())[21]!=113 || ((U*)hdr.data())[7]!=11)exit(34);
  D3D11_TEXTURE2D_DESC cube={1024,1024,11,6,DXGI_FORMAT_R16G16B16A16_FLOAT,{1,0},D3D11_USAGE_IMMUTABLE,8,0,D3D11_RESOURCE_MISC_TEXTURECUBE};
  D3D11_SUBRESOURCE_DATA layers[66]={};
  U off=128;
  for(U i=0;i<66;i++){
   U dim=1024u>>(i%11);
   layers[i]={hdr.data()+off,8*dim,0}; off+=8*dim*dim;
  }
  if(off!=hdr.size())exit(36);
  T env;OK(d->CreateTexture2D(&cube,layers,&env))
  D3D11_SHADER_RESOURCE_VIEW_DESC desc={cube.Format,D3D11_SRV_DIMENSION_TEXTURECUBEARRAY};
  desc.TextureCubeArray={0,11,0,1};OK(d->CreateShaderResourceView(env,&desc,resources))
  resources[1]=resources[12]=resources[13]=one(1,1,1,1);
  resources[3]=resources[11]=one(0,0,0,0);
  for(int i=0;i<3;i++)resources[7+i]=srv(rt[i]);
  sceneZ=tex(W,H,DXGI_FORMAT_R32_FLOAT,8);
  resources[10]=srv(sceneZ);
  lit=tex(W,H,DXGI_FORMAT_R32G32B32A32_FLOAT,32);
  OK(d->CreateRenderTargetView(lit,nullptr,&target))
  D3D11_SAMPLER_DESC s={};s.Filter=D3D11_FILTER_MIN_MAG_MIP_LINEAR;
  s.AddressU=s.AddressV=s.AddressW=D3D11_TEXTURE_ADDRESS_CLAMP;s.MaxLOD=11;s.ComparisonFunc=D3D11_COMPARISON_NEVER;
  OK(d->CreateSamplerState(&s,&sampler))
  float e[64]={},ao[]={1,1,0,0},desat[48]={},fog[]={0,0,1,1};
  e[0]=e[61]=1;desat[36]=desat[41]=desat[46]=1;
  constants[0]=buf(sizeof(e),4,e);constants[1]=buf(264*4,4);
  constants[2]=buf(sizeof(ao),4,ao);constants[3]=buf(sizeof(weather),4);
  constants[4]=buf(sizeof(desat),4,desat);constants[5]=buf(sizeof(fog),4,fog);
 }
 void setup(float* light,int preset){
  if(preset==3&&battle[4]<=0)exit(39);
  if(preset==4&&oblique[4]<=0)exit(39);
  if(preset==5&&sunlit[4]<=0)exit(39);
  memcpy(light,preset==5?sunlit:preset==4?oblique:preset==3?battle:weather,sizeof(weather));
  // Neutral direct light, grazing stress and the map preset use identical display exposure.
  if(preset<2){
   float x=preset==1?.91f:-.60f,y=preset==1?.27f:.68f;
   light[1]=-x;light[2]=-y;light[3]=-sqrtf(1-x*x-y*y);
   for(int j=0;j<3;j++)light[4+j]=preset==1?85500.f:66000.f;
   for(int i=0;i<6;i++)for(int j=0;j<3;j++)light[8+4*i+j]=i==2?1.94f:i==3?.83f:1.29f;
  }
  light[51]=300; light[75]=1;light[116]=.65f;
 }
 void draw(const float* cam,T depth,T stage,int preset,const string& path,FILE* movie=nullptr){
  using namespace DirectX;
  float view[264],light[120];memcpy(view,cam,sizeof(view));
  // Reconstruct the material camera at each pose; t10.x holds its real hardware depth.
  for(int k:{8,40}){
   XMFLOAT4X4 a;memcpy(&a,cam+k,64);auto m=XMMatrixInverse(nullptr,XMLoadFloat4x4(&a));
   XMStoreFloat4x4(&a,m);memcpy(view+(k==8?72:120),&a,64);
  }
  memcpy(view+148,cam+156,16);
  setup(light,preset);
  c->CopyResource(sceneZ,depth);
  c->UpdateSubresource(constants[1],0,nullptr,view,0,0);
  c->UpdateSubresource(constants[3],0,nullptr,light,0,0);
  D3D11_VIEWPORT v={0,0,(float)W,(float)H,0,1};
  dc->RSSetViewports(1,&v);
  dc->IASetPrimitiveTopology(D3D11_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
  dc->VSSetShader(vs,nullptr,0);dc->PSSetShader(ps,nullptr,0);
  dc->PSSetConstantBuffers(0,6,constants);dc->PSSetShaderResources(0,14,resources);
  for(int j=0;j<4;j++)dc->PSSetSamplers(j,1,&sampler);
  dc->OMSetRenderTargets(1,&target,nullptr);
  dc->Draw(3,0);
  ID3D11CommandList* cmd;OK(dc->FinishCommandList(FALSE,&cmd))
  c->ExecuteCommandList(cmd,TRUE);cmd->Release();
  c->CopyResource(stage,lit);
  D3D11_MAPPED_SUBRESOURCE map;OK(c->Map(stage,0,D3D11_MAP_READ,0,&map))
  FILE* out=movie?movie:fopen(path.c_str(),"wb");if(!out)exit(37);
  for(int y=0;y<H;y++){
   float* row=(float*)((B*)map.pData+y*map.RowPitch);
   if(fwrite(row,16,W,out)!=W)exit(38);
  }
  if(!movie)fclose(out);
  c->Unmap(stage,0);
 }
};
