"""Uncompressed BGRA DDS for locally authored port inputs."""
import struct
from PIL import Image

def dds(im,mips=True):
    w,h=im.size
    levels=[]
    while True:
        levels.append(im.tobytes('raw','BGRA'))
        if not mips or im.size==(1,1):break
        im=im.resize((max(1,im.width//2),max(1,im.height//2)),Image.Resampling.BOX)
    return b'DDS '+struct.pack('<31I',124,0x2100f,h,w,w*4,0,len(levels),*([0]*11),32,65,0,32,0xff0000,0xff00,0xff,0xff000000,0x401008 if mips else 4096,0,0,0,0)+b''.join(levels)
