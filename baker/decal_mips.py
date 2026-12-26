"""Use the actual BC7 mip chain in L2. Seal ONLY leaking perimeter blocks."""
from io import BytesIO
from pathlib import Path
import struct
import numpy as np
from PIL import Image

def levels(raw):
    if raw[:4]!=b'DDS ' or raw[84:88]!=b'DX10' or struct.unpack_from('<I',raw,128)[0]!=99:
        raise ValueError('Expected BC7 sRGB ground decal')
    h,w=struct.unpack_from('<II',raw,12)
    offset=148
    for mip in range(max(1,struct.unpack_from('<I',raw,28)[0])):
        length=((w+3)//4)*((h+3)//4)*16
        header=bytearray(raw[:148])
        struct.pack_into('<3I',header,12,h,w,length)
        struct.pack_into('<I',header,28,1)
        with Image.open(BytesIO(header+raw[offset:offset+length])) as image:
            yield mip,offset,np.asarray(image.convert('RGBA'))
        offset+=length
        w,h=max(1,w//2),max(1,h//2)

def edge_block(tile):
    # BC7 mode 6: transparent black endpoint + colour at the densest texel.
    # In a boundary block the anchor texel can be opaque, so reverse the
    # endpoints when necessary to retain the 3-bit anchor index.
    rgba=tile.reshape(16,4).astype('i4')
    peak=rgba[rgba[:,3].argmax()]
    end=(peak//2)*2
    if end[3]==0:return (64).to_bytes(16,'little')
    factors=np.array([0,4,9,13,17,21,26,30,34,38,43,47,51,55,60,64])
    idx=np.abs(rgba[:,3,None]*64-end[3]*factors).argmin(1)
    reverse=idx[0]>=8
    if reverse:idx=15-idx
    bits=64
    for ch,value in enumerate(end):
        bits|=int(value//2)<<(7+14*ch+(0 if reverse else 7))
    for i,k in enumerate(idx):
        bits|=int(k)<<(65 if i==0 else 64+4*i)
    return bits.to_bytes(16,'little')

def seal(path):
    out=bytearray(Path(path).read_bytes())
    for mip,off,a in levels(out):
        h,w=a.shape[:2]
        if min(h,w)<4:
            # A 2x2 or 1x1 mip cannot have a transparent perimeter and a centre.
            out[off:off+16]=edge_block(np.zeros((4,4,4),'u1'))
            continue
        if h%4 or w%4:raise ValueError('Use power-of-two ground textures')
        ys,xs=np.where(a[[0,-1],:,:].any(axis=2))
        blocks={(0 if y==0 else h//4-1,x//4) for y,x in zip(ys,xs)}
        ys,xs=np.where(a[:,[0,-1],:].any(axis=2))
        blocks.update((y//4,0 if x==0 else w//4-1) for y,x in zip(ys,xs))
        for y,x in blocks:
            tile=a[4*y:4*y+4,4*x:4*x+4].copy()
            if not y:tile[0]=0
            if not x:tile[:,0]=0
            if y==h//4-1:tile[-1]=0
            if x==w//4-1:tile[:,-1]=0
            start=off+(y*(w//4)+x)*16
            out[start:start+16]=edge_block(tile)
    Path(path).write_bytes(out)
