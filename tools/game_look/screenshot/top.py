import sys;sys.path.insert(0,'/root/dr')
import cellfmt,numpy as np,re
from PIL import Image,ImageDraw
def houses(p):
    r=cellfmt.read_objects(p);out={}
    for t,n,x,y,a,*_ in r:
        m=re.match(r'(mz_(?!sl|zur|stu|wych|przed|snop)[a-z0-9]+)',n)
        if m:
            out.setdefault((m[1],round(x/6),round(y/6)),[]).append((x,y,a,n))
    return [(k[0],np.mean([v[0] for v in V]),np.mean([v[1] for v in V]),V[0][2],len(V)) for k,V in out.items()]
def draw(p,x0,y0,s,k,out,fences=True):
    im=Image.new('RGB',(int(s*k),int(s*k)),'white');d=ImageDraw.Draw(im)
    mat=cellfmt.read_grid(p.replace('obj_quads','mat_map'),4096) if 0 else None
    for t,n,x,y,a,*_ in cellfmt.read_objects(p):
        X,Y=(x-x0)*k,(s-(y-y0))*k
        if not(0<=X<s*k and 0<=Y<s*k): continue
        if n.startswith('mzp_'): d.point((X,Y),'gray');d.ellipse((X-1,Y-1,X+1,Y+1),fill='gray')
        elif n.startswith('mz_'): d.ellipse((X-3,Y-3,X+3,Y+3),outline='red')
    for h in houses(p):
        X,Y=(h[1]-x0)*k,(s-(h[2]-y0))*k
        if 0<=X<s*k and 0<=Y<s*k: d.text((X+4,Y-4),f'{h[0][3:]} {h[1]:.0f},{h[2]:.0f}','black')
    im.save(out)
if __name__=='__main__':
    p='/root/au/A/MgH2/obj_quads.cell.loc_def.bin'
    k=[(q[2],q[3]) for q in cellfmt.read_objects(p) if 'mz_kx' in q[1]];k=np.array(k);print(k.min(0),k.max(0))
    c=(k.min(0)+k.max(0))/2
    draw(p,c[0]-200,c[1]-200,400,3,'man.png')
    draw(p,0,0,2048,.75,'all.png')
