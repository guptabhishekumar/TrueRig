import sys,os,time
from t3 import *
import pickle
def one(a):
    d,c,eye=a;o=f"res/{d.split('/')[-1]}_{c}_{eye}.pkl"
    if os.path.exists(o):return
    t0=time.time()
    try:
        D,cl,rob,wrist=load(d,c,eye);pr=Prior(530.,(640,360),sf=.02) if not wrist else Prior(730.,(640,360),sf=.03,spoint=1.0)
        rng=np.random.default_rng(7);use=rng.random(D.n)>.25;r=find_camera(D,pr,None,use=use)
        out=dict(ep=d.split('/')[-1],cam=c,eye=eye,wrist=wrist,n=D.n,cl=cl,dur=float(D.times[-1]-D.times[0]))
        if r is None:out['ok']=False
        else:
            cam=r['cam'];H=D.subset(~use&(rng.random(D.n)<.6),3)
            E1,_,_=assign(H,cam,pr);lg=Camera(cl,pr.f,pr.c,0,0,pr.rho);E0,_,_=assign(H,lg,pr);E0t,_,_=assign(H,lg.copy(tau=cam.tau),pr)
            k=np.linspace(0,len(D.times)-1,40).astype(int);T=rob.tip(D.times[k]+cam.tau);tip=T[:,:3,:3]@np.array([0,0,.15])+T[:,:3,3]
            if wrist:
                # a scene point under the hand, seen from the camera
                P=np.tile(np.array([0,0,.25]),(len(k),1))
            else:P=tip
            Y1=P@cam.A[:3,:3].T+cam.A[:3,3];Y0=P@cl[:3,:3].T+cl[:3,3]
            out.update(ok=True,A=cam.A,f=cam.f,c=cam.c,tau=cam.tau,rho=cam.rho,cov=r['cov'],info=r['info'],on=r['on'],starts=r['starts'],
              nt=int(r['keep'].sum()),bod=np.bincount(r['lab'],minlength=6),held=E1.min(0),held_log=E0.min(0),held_log_t=E0t.min(0),
              tip_mm=np.linalg.norm(Y1-Y0,axis=1)*1e3,tip_px=np.linalg.norm(cam.project(Y1)-lg.project(Y0),axis=1),tipY=Y1,
              rotspan=float(np.degrees(np.linalg.norm(R.from_matrix(T[:,:3,:3]).as_rotvec(),axis=1).std())),tiprange=np.ptp(tip,0))
        out['sec']=time.time()-t0
    except Exception as e:
        out=dict(ep=d,cam=c,eye=eye,ok=False,err=repr(e))
    pickle.dump(out,open(o,"wb"))
if __name__=="__main__":
    os.makedirs("res",exist_ok=True)
    J=[(d,f.split('/')[-1][:-6],e) for d in sorted(glob.glob("ep/*_*"),key=lambda x:(x.split('_')[-1],x)) for f in sorted(glob.glob(d+"/*_0.npz")) for e in (0,1)]
    print(len(J),flush=True)
    with ProcessPoolExecutor(4) as p:
        for i,_ in enumerate(p.map(one,J)):
            if i%40==0:print(i,flush=True)
    print('done',flush=True)
