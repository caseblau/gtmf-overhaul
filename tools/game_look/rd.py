# reads the layers with nothing of ours: own block walk + Pillow's BCn decoder
import struct,glob,numpy as np
from PIL import Image
G='/mnt/project-files/game-study/files/cells/'
GAME=['pge4_petropolye','ygg2_yazvische','pge2_peschanoe_s','kgd4_kostrino','kgg4_kalach_w']
def P(c,n):
    d=c if '/' in c else G+c
    g=glob.glob(d+'/'+n+'.cell*'); return g[0] if g else None
def raw(c,n): return open(P(c,n),'rb').read()
def atf(b):
    n=struct.unpack_from('<I',b,0x80)[0]; f=b[4:8]; r=[]
    for i in range(n):
        w,h,o=struct.unpack_from('<HHI',b,0x88+8*i); r.append((w,h,o+0x2000))
    return f,r
def mip(b,i):
    f,r=atf(b); w,h,o=r[i]; k,s={b'DXT1':(1,8),b'DXT5':(3,16),b'DXT3':(2,16)}[f]; W,H=max(4,w),max(4,h)
    return np.asarray(Image.frombytes('RGBA',(W,H),b[o:o+W*H//16*s],'bcn',k))[:h,:w]
