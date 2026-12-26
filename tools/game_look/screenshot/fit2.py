from fit import *
def fit2(X,uv,W,HH,s,f=1604,pr=250):
    # s: x,y,z,az,tilt ; f fixed; dx,dy with a prior
    def full(q): return np.r_[q[:5],f,q[5:7]]
    def fun(q):
        a,c=proj(full(q),X,W,HH);r=(a-uv).ravel();r=np.where(np.repeat(c,2)<1,3000,r);return np.r_[r,q[5:]/pr*10]
    r=least_squares(fun,np.r_[s,0,0],loss='soft_l1',f_scale=8,x_scale=[10,10,10,.1,.1,50,50],max_nfev=3000)
    q=full(r.x);a,_=proj(q,X,W,HH);return q,a-uv,r.cost
