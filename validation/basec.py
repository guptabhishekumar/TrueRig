# fair baseline for the clock: image motion against joint speed, best correlation, parabola peak
from t3 import *
import warnings;warnings.filterwarnings("ignore")
def lag(D,rob):
    dt=np.median(np.diff(D.times));o=np.lexsort((D.fi,D.tid));f,i,u=D.fi[o],D.tid[o],D.uv[o]
    s=(np.diff(i)==0)&(np.diff(f)==1);v=np.linalg.norm(np.diff(u,axis=0),axis=1)[s];k=f[1:][s];tm=(D.times[1:]+D.times[:-1])/2
    m=np.array([np.mean(v[k==j]) if (k==j).any() else 0 for j in range(1,len(D.times))])/np.maximum(np.diff(D.times),1e-3)
    sp=rob.spline.derivative();L=np.arange(-.3,.301,.005)
    c=np.array([np.corrcoef(m,np.linalg.norm(sp(np.clip(tm+l,rob.t[0],rob.t[-1])),axis=1))[0,1] for l in L]);j=int(np.nanargmax(c))
    if 0<j<len(L)-1:
        a,b,g=c[j-1:j+2];return (L[j]+.005*.5*(a-g)/(a-2*b+g))*1e3
    return L[j]*1e3
if __name__=="__main__":
    out={}
    for d in sorted(glob.glob("ep/*_*")):
        for f in sorted(glob.glob(d+"/*_0.npz")):
            c=f.split('/')[-1][:-6]
            try:
                v=[lag(*[x for x in load(d,c,e)][0:3:2]) for e in (0,1)];w=load(d,c,0)[3];out[(d.split('/')[-1],c)]=(w,*v)
            except Exception as e:print(d,c,repr(e)[:90])
    import pickle;pickle.dump(out,open("basec.pkl","wb"))
    V=np.array([(w,a,b) for w,a,b in out.values()])
    for w in (0,1):
        x=V[V[:,0]==w][:,1:];print('wrist' if w else 'fixed',len(x),'median',np.median(x).round(1),'IQR',np.percentile(x,[5,25,75,95]).round(0),'L-R median abs',np.median(np.abs(x[:,0]-x[:,1])).round(1),'within 10ms of 41:',(np.abs(x-41)<10).mean().round(2))
