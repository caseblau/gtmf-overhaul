# every house of a square with all its parts: can one see in, is there a room, a floor, dividing walls?
import sys,struct,collections,re; sys.path[:0]=['/root/dr','/root/au']
import numpy as np,azg2,rd,cellfmt as C
from hov import T,F,G
from embreex import rtcore_scene as rs
from embreex.mesh_construction import TriangleMesh
S={}
def tri(n):
    m=T.get(n,{}).get('mesh',n)
    if m in S: return S[m]
    S[m]=None; r=[]
    names=[m]+[m+f'_c{i}' for i in range(1,9) if m+f'_c{i}.mesh' in F]+[x for x in (T.get(n,{}).get('cplx','') or '').split(';') if x]+[x for x in (T.get(n,{}).get('addins','') or '').split(';') if x]
    for k in names:
        p=F.get(k+'.mesh') or G.get(k+'.mesh')
        if not p and k in T: p=F.get(T[k].get('mesh',k)+'.mesh')
        if not p: continue
        q=azg2.read(p); i=next(i for i,b in enumerate(q['blocks']) if b['tag']!='PNTl'); b=q['blocks'][i]; W=np.array([x['world'] for x in azg2.lod_nodes(q,i)]); v=b['pos'].astype(float)
        if len(W): v=np.einsum('ni,nij->nj',np.c_[v,np.ones(len(v))],W[np.clip(b['bone'],0,len(W)-1)])[:,:3]
        r.append(v[b['idx'][:len(b['idx'])//3*3].astype(int).reshape(-1,3)])
    S[m]=np.concatenate(r) if r else None; return S[m]
def cast(s,o,d):
    o=np.ascontiguousarray(o,np.float32); d=np.ascontiguousarray(np.broadcast_to(d,o.shape),np.float32); r=s.run(o,d,output=1); t=r['tfar'].astype(float); t[r['primID']<0]=np.inf; return t
def look(c):
    g=collections.defaultdict(list)
    for t,n,x,y,r,a,_ in C.read_objects(rd.P(c,'obj_quads')):
        if 'build' in (t or '') or (n.startswith('mz_') and T.get(n,{}).get('abs_hei')=='1'):
            k=re.sub(r'(_.*)?$','',n[3:]) if n.startswith('mz_') else n
            for (k2,x2,y2),l in g.items():
                if k2==k and abs(((r-l[0][1]+np.pi)%(2*np.pi))-np.pi)<.05 and (x-x2)**2+(y-y2)**2<(9 if k!='farm1' else 1)**2: l.append((n,r,x-x2,y-y2)); break
            else: g[k,x,y].append((n,r,0,0))
    seen={}
    for (k,x,y),l in g.items():
        st=sorted({re.sub('.*_s','',n) for n,*_ in l if re.search(r'_s\d$',n)}); key=k+' s'+'/'.join(st)
        q=[]
        for n,r,dx,dy in l:
            a=tri(n)
            if a is None: continue
            cs,sn=np.cos(r),np.sin(r); q.append(a+np.array([cs*dx-sn*dy,0,sn*dx+cs*dy]))
        if not q or key in seen and seen[key][0]>=len(l): continue
        P=np.concatenate(q); b0,b1=np.percentile(P.reshape(-1,3),[1,99],0)
        if (b1-b0)[[0,2]].min()<2.5 or b1[1]<1.8: continue
        s=rs.EmbreeScene(); TriangleMesh(s,P.astype(np.float32)); rng=np.random.default_rng(1)
        # points inside at eye height that have a roof over them
        o=np.c_[rng.uniform(b0[0]+1,b1[0]-1,300),np.full(300,1.6),rng.uniform(b0[2]+1,b1[2]-1,300)]; up=cast(s,o,(0,1,0)); o=o[np.isfinite(up)][:60]
        if len(o)<10: seen[key]=(len(l),'no roof'); continue
        dn=cast(s,o,(0,-1,0)); floor=((dn<1.75)).mean()
        a=np.linspace(0,2*np.pi,180,endpoint=False); O=np.repeat(o,180,0); D=np.tile(np.c_[np.cos(a),0*a,np.sin(a)],(len(o),1)); t=cast(s,O,D); out=np.isinf(t).mean(); far=np.median(t[np.isfinite(t)])
        # from outside towards the walls at window height: first hit well inside the hull = one sees into a room
        hx,hz=(b1-b0)[[0,2]]/2; m=(b0+b1)/2; w=[]
        for e,ax in((hx,0),(hz,2)):
            for sg in(1,-1):
                u=rng.uniform(-1,1,3000)*(hz if ax==0 else hx)*.9; h=rng.uniform(.9,2.1,3000); q0=np.zeros((3000,3)); q0[:,ax]=m[ax]+sg*(e+3); q0[:,2-ax]=m[2-ax]+u; q0[:,1]=h; d=np.zeros(3); d[ax]=-sg; t=cast(s,q0,d); w.append((t>3+1.2).mean())
        seen[key]=(len(l),'%2d parts, size %.0fx%.0f, sees out %.1f %%, room depth %.1f m, floor %.0f %%, wall open at window height %s %%'%(len(l),*(b1-b0)[[0,2]],100*out,far,100*floor,[round(100*v) for v in w]))
    return seen
if __name__=='__main__':
    for c in sys.argv[1:]:
        print(c)
        for k,v in sorted(look(c).items()): print('  ',k,v[1])
