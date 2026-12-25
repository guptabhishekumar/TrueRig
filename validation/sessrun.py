import sys,os,glob,json,time;sys.path.insert(0,'..')
os.environ["OPENBLAS_NUM_THREADS"]="1"
from concurrent.futures import ProcessPoolExecutor
def one(d):
    o=d+"/demo_result.json"
    if os.path.exists(o):return
    import cv2;cv2.setNumThreads(1)
    from truerig.records import read_droid;from truerig.run import check_recording
    try:json.dump(check_recording(read_droid(d)),open(o,"w"))
    except Exception as e:print(d,repr(e),flush=True)
if __name__=="__main__":
    L=sorted(glob.glob('./se/*_*'),key=lambda x:(x.split('_')[-1],x))
    with ProcessPoolExecutor(4) as p:
        for i,_ in enumerate(p.map(one,L)):print(i,flush=True) if i%8==0 else 0
    print('done')
