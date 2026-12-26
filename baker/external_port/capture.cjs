// Trusted self-contained pages only. No host bindings, external network, or user profile.
const fs=require('node:fs'), path=require('node:path')
const {chromium}=require('playwright-core')
const [source,out,timesArg]=process.argv.slice(2)
async function main(){
 const browser=await chromium.launch({channel:'msedge',headless:true,chromiumSandbox:true,args:['--enable-webgl','--ignore-gpu-blocklist']})
 try{
  const ctx=await browser.newContext({serviceWorkers:'block',acceptDownloads:false,viewport:{width:960,height:540}})
  const local='https://fx.local.invalid/index.html'
  await ctx.setOffline(true)
  await ctx.route('**/*',r=>r.request().url()===local?r.fulfill({contentType:'text/html; charset=utf-8',body:fs.readFileSync(source)}):r.abort())
  const page=await ctx.newPage()
  let errors=[]
  page.on('pageerror',e=>errors.push(e.message.slice(0,256)))
  await page.addInitScript(()=>{
    const ids=new Map()
    window.xp={draws:[],programs:[],active:true}
    for(const cls of [WebGL2RenderingContext,WebGLRenderingContext]){
     const p=cls.prototype
     for(const key of ['drawArrays','drawElements','drawArraysInstanced','drawElementsInstanced']){
      const orig=p[key];if(!orig)continue
      p[key]=function(...a){
        const g=this, state=window.xp,pr=g.getParameter(g.CURRENT_PROGRAM)
        if(pr&&state.active){
         if(g.getParameter(g.FRAMEBUFFER_BINDING))throw Error('Offscreen render targets require an adapter')
         if(state.canvas&&state.canvas!==g.canvas)throw Error('Isolate one WebGL canvas')
         if(!ids.has(pr)){
          const src={}
          for(const sh of g.getAttachedShaders(pr))src[g.getShaderParameter(sh,g.SHADER_TYPE)===g.FRAGMENT_SHADER?'frag':'vert']=g.getShaderSource(sh)
          ids.set(pr,state.programs.length);state.programs.push(src)
         }
         if(state.draws.length>=128)throw Error('Over 128 draws: export a smaller isolated effect')
         const params={},texture={},attrs={},indexed=key.includes('Elements')
         for(let j=0;j<g.getProgramParameter(pr,g.ACTIVE_UNIFORMS);j++){
          const u=g.getActiveUniform(pr,j),v=g.getUniform(pr,g.getUniformLocation(pr,u.name))
          if(u.type===g.SAMPLER_2D&&g.getBufferSubData){
           const old=g.getParameter(g.ACTIVE_TEXTURE),fb=g.getParameter(g.READ_FRAMEBUFFER)
           const f=g.createFramebuffer()
           try{
            g.activeTexture(g.TEXTURE0+v)
            const t=g.getParameter(g.TEXTURE_BINDING_2D)
            const size=state.sizes?.get(t)
            if(size&&size[0]*size[1]<=4194304){
             g.bindFramebuffer(g.READ_FRAMEBUFFER,f)
             g.framebufferTexture2D(g.READ_FRAMEBUFFER,g.COLOR_ATTACHMENT0,g.TEXTURE_2D,t,0)
             if(g.checkFramebufferStatus(g.READ_FRAMEBUFFER)===g.FRAMEBUFFER_COMPLETE){
              const pixels=new Uint8Array(size[0]*size[1]*4)
              g.readPixels(0,0,...size,g.RGBA,g.UNSIGNED_BYTE,pixels)
              texture[u.name]={size,bytes:pixels.toBase64()}
             }
            }
           }finally{g.bindFramebuffer(g.READ_FRAMEBUFFER,fb);g.activeTexture(old);g.deleteFramebuffer(f)}
          }else params[u.name]=ArrayBuffer.isView(v)?Array.from(v):v
         }
         let indices=null
         if(g.getBufferSubData&&key!=='drawElementsInstanced'&&key!=='drawArraysInstanced'&&a[0]===g.TRIANGLES){
          const count=indexed?a[1]:a[2]
          if(count>196608)throw Error('Split large draws before export')
          if(indexed){
           const ctor=a[2]===g.UNSIGNED_SHORT?Uint16Array:a[2]===g.UNSIGNED_INT?Uint32Array:Uint8Array
           const arr=new ctor(count);g.getBufferSubData(g.ELEMENT_ARRAY_BUFFER,a[3],arr);indices=Array.from(arr)
          }else indices=Array.from({length:count},(_,j)=>a[1]+j)
          const old=g.getParameter(g.ARRAY_BUFFER)
          try{
           for(let j=0;j<g.getProgramParameter(pr,g.ACTIVE_ATTRIBUTES);j++){
            const attr=g.getActiveAttrib(pr,j),loc=g.getAttribLocation(pr,attr.name)
            if(loc<0)continue
            const get=k=>g.getVertexAttrib(loc,k)
            if(!get(g.VERTEX_ATTRIB_ARRAY_ENABLED)||get(g.VERTEX_ATTRIB_ARRAY_TYPE)!==g.FLOAT)continue
            const size=get(g.VERTEX_ATTRIB_ARRAY_SIZE),stride=get(g.VERTEX_ATTRIB_ARRAY_STRIDE)/4||size
            const offset=g.getVertexAttribOffset(loc,g.VERTEX_ATTRIB_ARRAY_POINTER)/4
            g.bindBuffer(g.ARRAY_BUFFER,get(g.VERTEX_ATTRIB_ARRAY_BUFFER_BINDING))
            const n=g.getBufferParameter(g.ARRAY_BUFFER,g.BUFFER_SIZE)
            if(n>16777216)throw Error('Split vertex buffers before export')
            const arr=new Float32Array(n/4);g.getBufferSubData(g.ARRAY_BUFFER,0,arr)
            const rows=[]
            for(let at=offset;at+size<=arr.length;at+=stride)rows.push(Array.from(arr.subarray(at,at+size)))
            attrs[attr.name]=rows
           }
          }finally{g.bindBuffer(g.ARRAY_BUFFER,old)}
         }
         state.draws.push({program:ids.get(pr),kind:key,mode:a[0],params,texture,attrs,indices,blend:g.isEnabled(g.BLEND)?[g.getParameter(g.BLEND_SRC_RGB),g.getParameter(g.BLEND_DST_RGB)]:null})
         if(!state.canvas)requestAnimationFrame(()=>{if(!window.renderAt)state.active=false})
         state.canvas=g.canvas
        }
        return orig.apply(g,a)
      }
     }
     const image=p.texImage2D
     p.texImage2D=function(...a){
      if(a[0]===this.TEXTURE_2D&&a[1]===0){
       const t=this.getParameter(this.TEXTURE_BINDING_2D)
       if(t)(window.xp.sizes??=new WeakMap()).set(t,a.length>=9?[a[3],a[4]]:[a[5].width,a[5].height])
      }
      return image.apply(this,a)
     }
    }
  })
  await page.goto(local)
  await page.waitForFunction(()=>typeof window.renderAt==='function'||window.xp.draws.length>0,null,{timeout:12000})
  const timed=await page.evaluate(()=>typeof window.renderAt==='function')
  const times=timed?JSON.parse(timesArg):[null]
  const data={timed,frames:[]}
  for(const time of times){
   const row=await page.evaluate(async t=>{
    const s=window.xp
    if(t!==null){s.draws=[];s.active=true;await window.renderAt(t)}
    s.active=false
    return {time:t,draws:s.draws,image:t!==null?s.canvas?.toDataURL('image/png'):null}
   },time)
   if(row.image)fs.writeFileSync(path.join(out,'reference_'+data.frames.length+'.png'),Buffer.from(row.image.split(',')[1],'base64'),{flag:'wx'})
   delete row.image;data.frames.push(row)
  }
  data.programs=await page.evaluate(()=>window.xp.programs)
  if(errors.length)throw Error(errors.join('\n'))
  fs.writeFileSync(path.join(out,'capture.json'),JSON.stringify(data),{flag:'wx'})
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e.message);process.exitCode=1})
