import pickle,glob,sys,numpy as np
from collections import defaultdict
sys.path.insert(0,'..')
from truerig.geometry import *
DEV={"AUTOLab","TRI","ILIAD","IRIS","PennPAL","RAD"}
def rows():
    D=defaultdict(dict)
    for f in glob.glob('./res/*.pkl'):
        r=pickle.load(open(f,'rb'));D[(r['ep'],r['cam'])][r['eye']]=r
    return D
def base(AL,AR):  # right camera pose in left camera
    return AL@inverse(AR)
def err(T,wrist):
    b=np.array([.063 if wrist else .12,0,0]);return np.linalg.norm(T[:3,3]-b)*1e3,np.degrees(np.linalg.norm(R.from_matrix(T[:3,:3]).as_rotvec()))
from scipy.spatial.transform import Rotation as R
if __name__=="__main__":
    D=rows();dev=[]
    print(len(D),'cams')
    for (ep,cam),e in sorted(D.items()):
        lab=ep.split('_')[0]
        if '--held' not in sys.argv and lab not in DEV:continue
        if len(e)<2:continue
        a,b=e[0],e[1]
        if not(a['ok'] and b['ok']):print(ep,cam,'FAILED',a.get('err'),b.get('err'));continue
        m=err(base(a['A'],b['A']),a['wrist']);l=err(base(a['cl'],b['cl']),a['wrist'])
        s=[np.sqrt(np.diag(x['cov'])) for x in (a,b)]
        print(f"{ep:11s}{cam} {'W' if a['wrist'] else 'S'} pair mine {m[0]:5.0f}mm {m[1]:5.2f}d | log {l[0]:5.0f}mm {l[1]:5.2f}d | vs log {np.sqrt((a['tip_mm']**2).mean()):4.0f} {np.sqrt((b['tip_mm']**2).mean()):4.0f}mm {np.median(a['tip_px']):4.0f}px | tau {a['tau']*1e3:5.1f} {b['tau']*1e3:5.1f} rho {a['rho']*1e3:4.0f} {b['rho']*1e3:4.0f} f {a['f']:.0f} {b['f']:.0f} n {a['nt']} {b['nt']} | held<2.5 {np.mean(a['held']<2.5):.2f} {np.mean(b['held']<2.5):.2f} log {np.mean(a['held_log']<2.5):.2f} rot {a['rotspan']:.0f} sd {s[0][3:6].max()*1e3:.1f} {s[1][3:6].max()*1e3:.1f}")
