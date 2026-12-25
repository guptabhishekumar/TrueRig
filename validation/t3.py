import sys,os;sys.path.insert(0,os.path.expanduser('~/truerig'))
import h5py,glob,json,time,numpy as np
from scipy.spatial.transform import Rotation as R
from truerig.geometry import *;from truerig.robots import *;from truerig.solver import *;from truerig.fit import *;from truerig.tracks import clean
from concurrent.futures import ProcessPoolExecutor
def load(d,c,eye):
    h=h5py.File(d+"/trajectory.h5");m=json.load(open(glob.glob(d+"/metadata*")[0]));T=h['observation/timestamp'];t0=T['robot_state/read_start'][0]
    rob=JointRobot((T['robot_state/read_start'][:]-t0)/1e3,h['observation/robot_state/joint_positions'][:])
    ct=(T['cameras/%s_estimated_capture'%c][:]-t0)/1e3;wrist=int(h['observation/camera_type/'+c][0])==0
    e='_left' if eye==0 else '_right'
    E=h['observation/camera_extrinsics']
    cl=inverse(pose_from_xyz_euler(E[c+e+('_gripper_offset' if wrist else '')][0]))
    z=np.load(d+"/"+c+"_%d.npz"%eye);ok=z['f']<len(ct)
    mot=(lambda t,z=None:carried(rob.at(t,z))) if wrist else rob.at
    D=Data(mot,ct,z['f'][ok],z['i'][ok],z['u'][ok],720,wrist);return D,cl,rob,wrist
def job(a):
    d,c,eye,use_claim=a;t=time.time();D,cl,rob,wrist=load(d,c,eye)
    pr=Prior(530. if not wrist else 700.,(640,360),sf=.02 if not wrist else .10,spoint=.12 if not wrist else 1.0)
    r=find_camera(D,pr,cl if use_claim else None)
    if r is None:return d,c,eye,None
    cam=r['cam'];g=pose_gap(inverse(cam.A),inverse(cl));s=score(D.subset(np.random.default_rng(1).permutation(D.n)<400,3),cam,pr,2.0)
    sd=np.sqrt(np.diag(r['cov']))
    return d,c,eye,dict(wrist=wrist,n=D.n,gap=g,f=cam.f,c=cam.c.tolist(),tau=cam.tau*1e3,rho=cam.rho*1e3,sd_t=(sd[3:6]*1e3).tolist(),sd_tau=sd[10]*1e3,share=s,starts=r['starts'],A=cam.A,cl=cl,sec=time.time()-t)
def show(o):
    d,c,e,r=o
    print(d.split('/')[-1],c,e,'NONE' if r is None else "%s n%5d gap %5.0f mm %5.2f deg f %.0f c %.0f %.0f tau %5.1f±%.1f rho %4.1f sd %s share %.2f %s %.0fs"%('W' if r['wrist'] else 'S',r['n'],*r['gap'],r['f'],*r['c'],r['tau'],r['sd_tau'],r['rho'],np.round(r['sd_t'],1),r['share'],r['starts'][:4],r['sec']),flush=True)
if __name__=="__main__":
    eps=sys.argv[2:];uc=int(sys.argv[1]);J=[]
    for d in eps:
        for f in sorted(glob.glob(d+"/*_0.npz")):J.append((d,f.split('/')[-1][:-6],0,uc))
    with ProcessPoolExecutor(3) as p:
        for o in p.map(job,J):show(o)
