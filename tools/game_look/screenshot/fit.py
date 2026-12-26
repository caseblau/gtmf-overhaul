import sys;sys.path.insert(0,'/root/dr')
import numpy as np,pha6
from scipy.optimize import least_squares
def H(p): return pha6.decode(p+'/hei_map.cell.loc_def.bin')[0].astype(np.float32)*320/65535
def at(h,x,y):
    n=h.shape[0]//2048; return h[np.clip((np.asarray(y)*n).astype(int),0,h.shape[0]-1),np.clip((np.asarray(x)*n).astype(int),0,h.shape[1]-1)]
def proj(p,X,W,HH):
    # p: x,y,z,az,tilt,f ; az clockwise from north; crop centre dx,dy
    x,y,z,az,ti,f=p[:6];dx,dy=(p[6],p[7]) if len(p)>6 else (0,0)
    F=np.array([np.sin(az)*np.cos(ti),np.cos(az)*np.cos(ti),np.sin(ti)]);R=np.array([np.cos(az),-np.sin(az),0]);U=np.cross(R,F)
    d=X-np.array([x,y,z]);c=d@F
    return np.c_[W/2+dx+f*(d@R)/c,HH/2+dy-f*(d@U)/c],c
def fit(X,uv,W,HH,starts,fd=True,free=True):
    best=None
    for s in starts:
        def fun(q):
            a,c=proj(q,X,W,HH);r=(a-uv).ravel();r=np.where(np.repeat(c,2)<1,2000,r)
            return np.r_[r,(q[6:]/80 if len(q)>6 else [])]
        r=least_squares(fun,s,loss='soft_l1',f_scale=10,x_scale=[10,10,10,.1,.1,200]+[50,50]*free)
        if best is None or r.cost<best.cost: best=r
    a,_=proj(best.x,X,W,HH);return best.x,a-uv
