"""Local D3D11 WARP side pass. No window or connection to the game process."""
import ctypes as c
import struct
import numpy as np

P,U,I,Z,F = c.c_void_p,c.c_uint32,c.c_int32,c.c_size_t,c.c_float
ref=c.byref

def check(hr):
    if hr<0:
        raise ValueError(f'D3D11 WARP: 0x{hr&0xffffffff:08x}')

def method(obj,idx,rt,*types):
    table=c.cast(obj,c.POINTER(c.POINTER(P))).contents
    return c.WINFUNCTYPE(rt,P,*types)(table[idx])

def release(obj):
    if obj: method(obj,2,U)(obj)

def disassemble(code):
    fn=c.WinDLL('d3dcompiler_47.dll').D3DDisassemble
    fn.argtypes=[P,Z,U,P,P]
    blob=P()
    check(fn(code,len(code),0,None,ref(blob)))
    try:
        return c.string_at(method(blob,3,P)(blob)).decode('ascii')
    finally:
        release(blob)

class Input(c.Structure):
    _fields_=[('name',c.c_char_p),('index',U),('fmt',U),('slot',U),('offset',U),('per_instance',U),('step',U)]
class Initial(c.Structure):
    _fields_=[('data',P),('pitch',U),('stride',U)]
class Mapped(c.Structure):
    _fields_=[('ptr',P),('pitch',U),('stride',U)]

class Warp:
    def __init__(self,w,h):
        self.w,self.h=w,h
        self.dev,self.ctx,level=P(),P(),U()
        create=c.WinDLL("d3d11.dll").D3D11CreateDevice
        create.argtypes=[P,I,P,U,P,U,U,P,P,P]
        check(create(None,5,None,0,None,0,7,ref(self.dev),ref(level),ref(self.ctx)))
        self.owned=[self.dev,self.ctx]
        self.textures={}
        if level.value<0xb000: raise ValueError("SM5 required")
        # Single-sample HDR layer and staging readback. D24 from L2 is expanded to D32.
        self.target=self.tex(2,32)
        self.stage=self.tex(2,0,3,0x20000)
        self.rtv=self.mk(9,[P,P],self.target,None)
        self.depth=self.tex(40,64)
        self.dsv=self.mk(10,[P,P],self.depth,None)
        self.channel=self.tex(41,8)
        self.gbuffer=self.mk(7,[P,P],self.channel,None)
        self.cb=[self.buffer(None,4,size=16*n) for n in (64,16,16)]
        self.instance=self.buffer(None,1,size=144)
        # Premultiplied RGB. Store accumulated coverage (not game destination alpha)
        # to preserve the exact transmittance of stacked triangles during GL composite.
        desc=(U*66)(0,0,1,2,6,1,2,6,1,15)
        blend=self.mk(20,[P],desc)
        self.blend=blend
        self.call(35,[P,P,U],blend,None,0xffffffff)
        ds=self.mk(21,[P],(U*14)(1,0,4,0,65535,1,1,1,8,1,1,1,8))
        self.ds=ds
        self.call(36,[P,U],ds,0)
        self.rs={mode:self.mk(22,[P],(U*10)(3,mode,1,0,0,0,1,0,0,0)) for mode in (1,2,3)}
        desc=(U*13)(0x15,1,1,1,0,1,1,0,0,0,0,0,0x7f7fffff)
        sampler=self.mk(23,[P],desc)
        for fn in (10,26):self.call(fn,[U,U,P],0,16,(P*16)(*([sampler]*16)))
        self.call(44,[U,P],1,(F*6)(0,0,w,h,0,1))
        self.call(24,[U],4)
        for fn in (7,16):self.call(fn,[U,U,P],0,3,(P*3)(*self.cb))
        self.frame=np.empty((h,w,4),dtype='<f4')

    def __del__(self):
        for obj in reversed(getattr(self,'owned',())):release(obj)

    def mk(self,idx,types,*args):
        obj=P()
        check(method(self.dev,idx,I,*types,P)(self.dev,*args,ref(obj)))
        self.owned.append(obj)
        return obj

    def call(self,idx,types,*args):
        method(self.ctx,idx,None,*types)(self.ctx,*args)

    def tex(self,fmt,bind,usage=0,read=0):
        return self.mk(5,[P,P],(U*11)(self.w,self.h,1,1,fmt,1,0,usage,bind,read,0),None)

    def buffer(self,data,bind,stride=0,size=0):
        initial=None
        if data is not None:
            data=np.ascontiguousarray(data)
            size=data.nbytes
            initial=Initial(data.ctypes.data,0,0)
        return self.mk(3,[P,P],(U*6)(size,0,bind,0,64 if stride else 0,stride),ref(initial) if initial else None)

    def image(self,path,raw,array=False):
        """Preserve the original block compression, color space and every supplied mip."""
        if array:path+='|array'
        if path in self.textures and self.textures[path][0]==raw:
            return self.textures[path][1]
        h,w,_,d,n=struct.unpack_from('<5I',raw,12)
        n=max(1,n)
        if not (0<w<=16384 and 0<h<=16384 and d<=1 and n<=max(w,h).bit_length()
                and not struct.unpack_from('<I',raw,112)[0]):
            raise ValueError('Expected 2D DDS: '+path)
        cc=raw[84:88]
        offset=128
        fmt={b'DXT1':71,b'DXT3':74,b'DXT5':77,b'ATI1':80,b'ATI2':83}.get(cc)
        if cc==b'DX10':
            fmt,dim,misc,count,_=struct.unpack_from('<5I',raw,128)
            if (dim,misc,count)!=(3,0,1):raise ValueError('Unsupported DDS dimension')
            offset+=20
        elif cc==bytes(4) and struct.unpack_from('<5I',raw,88)==(32,0xff0000,0xff00,0xff,0xff000000):
            fmt=87
        if fmt in (71,72,80,81):unit,block=8,4
        elif fmt in (74,75,77,78,83,84,95,96,98,99):unit,block=16,4
        elif fmt in (28,29,87,91):unit,block=4,1
        else:raise ValueError('Unmapped DDS format: '+path)
        levels=(Initial*n)()
        ptr=c.cast(c.c_char_p(raw),P).value
        for mip in range(n):
            pitch=((max(1,w>>mip)+block-1)//block)*unit
            size=pitch*((max(1,h>>mip)+block-1)//block)
            if offset+size>len(raw):raise ValueError('Truncated mip: '+path)
            levels[mip]=Initial(ptr+offset,pitch,size)
            offset+=size
        tex=self.mk(5,[P,P],(U*11)(w,h,n,1,fmt,1,0,1,8,0,0),levels)
        view=self.mk(7,[P,P],tex,(U*6)(fmt,5,0,n,0,1) if array else None)
        self.textures[path]=(raw,view)
        return view

    def update(self,obj,data,pitch=0):
        data=np.ascontiguousarray(data,dtype=np.float32 if not pitch else data.dtype)
        self.call(48,[P,U,P,P,U,U],obj,0,None,data.ctypes.data,pitch,0)

    def prepare(self,vs,ps,mesh,resources,cull,*,static_vertex_anim=False):
        fields=[Input(b'POSITION',0,2,0,0,0,0),Input(b'TEXCOORD',0,2,0,16,0,0)]
        fields.extend(Input(b'NORMAL',i,2,0,32+i*16,0,0) for i in range(3))
        fields.append(Input(b'COLOR',0,2,0,80,0,0))
        fields.extend(Input(b'POSITION',i+1,3 if i==7 else 2,1,i*16,1,1) for i in range(9))
        layout=self.mk(11,[P,U,P,Z],(Input*len(fields))(*fields),len(fields),vs,len(vs))
        vobj=self.mk(12,[P,Z,P],vs,len(vs),None)
        pobj=self.mk(15,[P,Z,P],ps,len(ps),None)
        verts=mesh['dx_vertices']
        idx=mesh['idx']
        if not len(idx) or len(idx)%3 or idx.max()>=len(verts) or not np.isfinite(verts).all():
            raise ValueError("Invalid RMV2 triangle stream")
        vb=self.buffer(verts,1)
        ib=self.buffer(idx,2)
        slots=(P*32)()
        for k,res in resources.items():
            if isinstance(res,np.ndarray):
                buf=self.buffer(res,8,res.nbytes)
                res=self.mk(7,[P,P],buf,(U*6)(0,1,0,1,0,0))
            slots[k]=res
        # A separate VS t3, never the PS texture table. With both switches
        # validated off the position is exactly static. No dynamic texture reads contribute.
        vs_params=None
        if static_vertex_anim:
            if not hasattr(self,'static_params'):
                zeros=np.zeros(63,'<f4')
                buf=self.buffer(zeros,8,zeros.nbytes)
                self.static_params=self.mk(7,[P,P],buf,(U*6)(0,1,0,1,0,0))
            vs_params=self.static_params
        return layout,vobj,pobj,vb,ib,len(idx),slots,self.rs[cull],57 if idx.itemsize==2 else 42,vs_params

    def begin(self,depth,vp,eye,t):
        self.call(33,[U,P,P],0,None,None)
        self.call(8,[U,U,P],0,32,(P*32)())
        z=np.ascontiguousarray(depth,dtype='<f4')
        if z.shape!=(self.h,self.w):raise ValueError("Invalid L2 depth extent")
        self.update(self.channel,z,4*self.w)
        self.call(47,[P,P],self.depth,self.channel)
        self.call(33,[U,P,P],1,ref(self.rtv),self.dsv)
        a=np.zeros((64,4),'<f4')
        a[0,:3]=eye
        a[10:14]=vp
        a[12]=(vp[2]+vp[3])*.5
        a[30:34]=np.linalg.inv(a[10:14].astype('d'))
        a[35,0]=t
        a[37]=a[39]=[self.w,self.h,1/self.w,1/self.h]
        self.camera=a
        self.update(self.cb[0],a)
        for b in self.cb[1:]:self.update(b,np.zeros((16,4),'<f4'))

    def draw(self,state,world,particle):
        if isinstance(state,dict):
            return self.extended.draw(state,world,particle)
        self.submit(state,world,particle)
        return self.read_color(self.target)

    def submit(self,state,world,particle,extended=False):
        layout,vs,ps,vb,ib,count,slots,rs,index_type,vs_params=state
        inst=np.zeros((9,4),'<f4')
        inst[:3]=world[:3]
        inst[3,3]=round(float(particle['alpha'])*1000)
        if extended:
            inst[4,3]=particle['alpha']
            if 'atlas' in particle:inst[4]=particle['atlas']
        inst[5,3]=particle['age']
        inst[6,:3]=particle['rgb']
        inst[6,3]=particle['alpha']
        self.update(self.instance,inst)
        self.call(50,[P,P],self.rtv,(F*4)())
        self.call(43,[P],rs)
        self.call(17,[P],layout)
        self.call(18,[U,U,P,P,P],0,2,(P*2)(vb,self.instance),(U*2)(96,144),(U*2)())
        self.call(19,[P,U,U],ib,index_type,0)
        self.call(25,[U,U,P],3,1,ref(vs_params) if vs_params else (P*1)())
        self.call(11,[P,P,U],vs,None,0)
        self.call(9,[P,P,U],ps,None,0)
        self.call(8,[U,U,P],0,32,slots)
        self.call(20,[U,U,U,I,U],count,1,0,0,0)

    def read_color(self,target):
        self.call(47,[P,P],self.stage,target)
        buf=Mapped()
        check(method(self.ctx,14,I,P,U,U,U,P)(self.ctx,self.stage,0,1,0,ref(buf)))
        try:
            src=(c.c_char*(buf.pitch*self.h)).from_address(buf.ptr)
            self.frame[:]=np.ndarray(self.frame.shape,'<f4',buffer=src,strides=(buf.pitch,16,4))
        finally:
            self.call(15,[P,U],self.stage,0)
        return self.frame
