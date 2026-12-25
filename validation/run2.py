import glob,time,json,os,cv2,numpy as np
from concurrent.futures import ProcessPoolExecutor,as_completed
from tr.tracks import tracks
def job(a):
    f,m,h=a;o=f[:-11]+"_%d.npz"%h
    if os.path.exists(o):return
    cv2.setNumThreads(1);r=tracks(f,m,half=h);np.savez(o,f=r[0],i=r[1],u=r[2],n=r[3])
J=[]
for d in sorted(glob.glob("ep/*_*"),key=lambda x:(x.split('_')[-1],x)):
    if not glob.glob(d+"/metadata*"):print("no meta",d);continue
    w=json.load(open(glob.glob(d+"/metadata*")[0])).get("wrist_cam_serial")
    J+=[(f,str(w) in f,h) for f in sorted(glob.glob(d+"/*-stereo.mp4")) for h in (0,1)]
print(len(J),flush=True);t=time.time()
with ProcessPoolExecutor(4) as p:
    F=[p.submit(job,j) for j in J]
    for k,x in enumerate(as_completed(F)):
        if x.exception():print(repr(x.exception()),flush=True)
        if k%40==0:print(k,round(time.time()-t),flush=True)
print("done",flush=True)
