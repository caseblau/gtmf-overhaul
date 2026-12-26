import sys,numpy as np
from PIL import Image
from scipy import ndimage as ndi
REF={'m':'/mnt/project-files/screenshots-26-dec_135354.jpg','v':'/mnt/project-files/screenshots-26-dec_134756_full.png','w':'/mnt/project-files/screenshots-26-dec_142117.jpg'}
# patches in the 2000-wide (manor), 1800-wide (village) pictures as I read them: x,y,half
P={'m':(2000,{'meadow lit':(1150,840,40),'meadow shade':(860,430,45),'straw field':(250,800,45),'straw field R':(1700,850,45),'stubble grey':(790,1000,30),'road':(1462,720,22),'barn roof lit':(980,500,14),'green strip':(545,900,25),'far meadow':(1800,240,25)}),
   'v':(1800,{'lawn':(480,560,45),'lawn far':(1050,60,30),'lawn low':(1000,800,18),'street':(1150,500,40),'street low':(1420,830,45),'roof thatch':(660,340,30),'roof tar':(1570,590,35),'wall white':(620,440,8),'roof lit':(800,430,10),'shed roof':(690,830,30)}),
   'w':(1684,{'road':(940,900,20),'field pale':(1150,450,40),'meadow L':(300,1000,50),'dark field':(1180,600,40),'far field':(500,260,30),'trench wall':(830,1060,8),'sky':(800,60,40),'horizon':(600,118,4),'verge green':(100,1080,40)})}
lin=lambda a:np.where(a<=10.31,a/3294.6,((a/255+.055)/1.055)**2.4)
def bands(g):   # contrast (std/mean) by size of detail in screenshot pixels
    o=[];p=g
    for s in(1,2,4,8): q=ndi.gaussian_filter(g,s);o.append((p-q).std()/g.mean()*100);p=q
    return o
if __name__=='__main__':
    k,f=sys.argv[1:3];A=Image.open(REF[k]).convert('RGB');B=Image.open(f).convert('RGB').resize(A.size,1);A=np.asarray(A).astype(float);B=np.asarray(B).astype(float);W,D=P[k];s=A.shape[1]/W
    for n,(x,y,h) in D.items():
        r=(slice(int((y-h)*s),int((y+h)*s)),slice(int((x-h)*s),int((x+h)*s)));a,b=A[r],B[r]
        ra=lin(a).mean((0,1))/lin(b).mean((0,1))
        print(f'{n:14s} game {a.mean((0,1)).round().astype(int)} ours {b.mean((0,1)).round().astype(int)} x{ra.round(2)}  detail% game',np.round(bands(a.mean(2)),1),'ours',np.round(bands(b.mean(2)),1))
