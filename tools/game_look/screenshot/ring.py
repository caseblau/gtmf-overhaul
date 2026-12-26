import sys,json,numpy as np
from scipy import ndimage as ndi
from top import houses
for d,o in((x.split('=')) for x in sys.argv[1:]):
    det=np.fromfile(f'/root/dr/view/{d}/det.bin','u1');n=int((det.size/4)**.5);det=det.reshape(n,n,4)[::n//2048,::n//2048].astype(float);g=det[...,0]/np.maximum(det.sum(2),1)
    H=np.array([(q[1],q[2]) for q in houses(o) if any(z in q[0] for z in('chata','dom','stod','obor','chlew','kam'))]);c=(((H[:,None]-H[None])**2).sum(2)<80**2).sum(1);V=H[c>=6]
    m=np.ones((2048,2048),bool);m[np.clip(V[:,1].astype(int),0,2047),np.clip(V[:,0].astype(int),0,2047)]=False;D=ndi.distance_transform_edt(m)
    print(d,len(V),'bare 8-30 m',(g[(D>8)&(D<30)]<.4).mean().round(2),'grass',g[(D>8)&(D<30)].mean().round(2))
