# all level-standing parts of a square together: where does nothing touch the ground?
import sys,struct,collections; sys.path[:0]=['/root/dr','/root/au']
import numpy as np,azg2,rd,cellfmt as C
from hov import T,F,G
from t2h import H
from scipy import ndimage as N
S={}
def pts(n):
    m=T.get(n,{}).get('mesh',n)
    if m in S: return S[m]
    S[m]=None; p=F.get(m+'.mesh') or G.get(m+'.mesh')
    if not p: return
    q=azg2.read(p); b=next(b for b in q['blocks'] if b['tag']!='PNTl'); W=np.array([x['world'] for x in azg2.lod_nodes(q,q['blocks'].index(b) if 0 else [i for i,z in enumerate(q['blocks']) if z is b][0])]); v=b['pos'].astype(float)
    if len(W): v=np.einsum('ni,nij->nj',np.c_[v,np.ones(len(v))],W[np.clip(b['bone'],0,len(W)-1)])[:,:3]
    t=v[b['idx'][:len(b['idx'])//3*3].astype(int).reshape(-1,3)]; out=[v]
    L=np.linalg.norm(t[:,1]-t[:,0],axis=1)+np.linalg.norm(t[:,2]-t[:,0],axis=1); k=np.clip((L/.25).astype(int),0,40)
    for j in np.unique(k):
        if j==0: continue
        a,c=np.meshgrid(np.linspace(0,1,j+1),np.linspace(0,1,j+1)); s=(a+c)<=1; a,c=a[s],c[s]; q=t[k==j]
        out.append((q[:,None,0]*(1-a-c)[:,None]+q[:,None,1]*a[:,None]+q[:,None,2]*c[:,None]).reshape(-1,3))
    v=np.vstack(out); g=np.round(v[:,[0,2]]*5).astype(int); o=np.argsort(v[:,1]); _,i=np.unique(g[o],axis=0,return_index=True); S[m]=v[o][i]; return S[m]
def run(c,hc):
    h=H(hc); W=np.full((8192,8192),np.inf,np.float32); own={}
    ob=[a for a in C.read_objects(rd.P(c,'obj_quads')) if T.get(a[1],{}).get('surf_place')!='1' and not a[1].startswith(('mzp_','mzt_','mz_podwal','mz_piecrest','bunker'))]
    for t,n,x,y,r,a,_ in ob:
        v=pts(n)
        if v is None: continue
        z=struct.unpack('<f',struct.pack('<I',a))[0]; Z=z if T.get(n,{}).get('abs_hei')=='1' else z+h[min(4095,int(round(y*2))),min(4095,int(round(x*2)))]
        cs,sn=np.cos(r),np.sin(r); X=x+cs*v[:,0]+sn*v[:,2]; Y=y-sn*v[:,0]+cs*v[:,2]; i=np.clip((X*4).astype(int),0,8191); j=np.clip((Y*4).astype(int),0,8191); np.minimum.at(W,(j,i),(Z+v[:,1]).astype(np.float32))
    J,I=np.nonzero(np.isfinite(W)); g=N.map_coordinates(h,[(J+.5)/2,(I+.5)/2],order=1,mode='nearest'); gap=np.full(W.shape,np.inf,np.float32); gap[J,I]=W[J,I]-g
    lab,k=N.label(N.binary_dilation(np.isfinite(W),iterations=2)); R=[]
    for q,s in enumerate(N.find_objects(lab),1):
        p=gap[s].copy(); p[lab[s]!=q]=np.inf
        low=np.nanmin(p); low1=N.minimum_filter(p,5); foot=(p<.9)
        if foot.sum()<8: R.append((low,1.,0,s[1].start/4,s[0].start/4,0)); continue
        # outer foot only: a low cell with free ground within 1 m outside the cluster
        out=N.binary_dilation(~N.binary_fill_holes(N.binary_dilation(np.isfinite(p),iterations=2)),iterations=6); f=foot&out
        air=(low1>.06)&f; R.append((float(low),float(air.sum()/max(1,f.sum())),int(air.sum()),s[1].start/4,s[0].start/4,int(np.isfinite(p).sum()/16)))
    return R,ob,gap
if __name__=='__main__':
    for lab,c,hc in(('Aug','/root/au/A/MgH2','/root/au/O/MgH2'),('Jan','/root/au/J/MgG5','/root/au/O/MgG5')):
        R,ob,gap=run(c,hc); R=[r for r in R if r[5]>3]; print(lab,len(R),'groups larger than 3 m2; nothing touches the ground:',sum(r[0]>.03 for r in R)); a=np.array([r[1] for r in R]); print(' share of the outer foot in the air >6 cm, pct 50/75/90',np.percentile(a,[50,75,90]).round(2))
        for r in sorted(R,key=lambda r:-r[2])[:14]:
            nn=collections.Counter(o[1] for o in ob if r[3]-6<o[2]<r[3]+20 and r[4]-6<o[3]<r[4]+20).most_common(4); print(' ',[round(float(v),2) for v in r],[n for n,_ in nn])
        np.save('/root/au/gap_'+lab,np.where(np.isfinite(gap),gap,99).astype('f2'))
