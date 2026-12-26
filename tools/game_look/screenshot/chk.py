from meas import *
def L(a): return (lin(a.astype(float)).mean((0,1))@[.2126,.7152,.0722])
def pat(f,ref,W,q):
    A=np.asarray(Image.open(f).convert('RGB').resize(Image.open(ref).size,1)).astype(float);s=A.shape[1]/W;x,y,h=q
    return A[int((y-h)*s):int((y+h)*s),int((x-h)*s):int((x+h)*s)]
D=P['m'][1]
for n,f in(('game',REF['m']),('before','m0.jpg'),('now','m5.jpg')): print('shade/lit',n,round(L(pat(f,REF['m'],2000,D['meadow shade']))/L(pat(f,REF['m'],2000,D['meadow lit'])),2))
# leaves: green/dark points in the same two crowns, read off the village picture
for n,f in(('game',REF['v']),('before','v0.jpg'),('now','v5.jpg')):
    A=np.asarray(Image.open(f).convert('RGB').resize((1800,1114),1)).astype(float)
    for nm,(x0,y0,x1,y1) in {'crown left low':(220,960,390,1130),'crown by lane':(560,710,650,830)}.items():
        c=A[y0:min(y1,1114),x0:x1].reshape(-1,3);m=c.mean(1);d=c[m<np.percentile(m,30)];print(n,nm,'dark 30 %',d.mean(0).round().astype(int))
# far patch differences inside the winter/any: field tones
for n,f in(('game',REF['m']),('now','m5.jpg')): print('straw R vs stubble',n,round(L(pat(f,REF['m'],2000,D['straw field R']))/L(pat(f,REF['m'],2000,D['stubble grey'])),2))
