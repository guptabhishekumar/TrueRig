import json,random
from concurrent.futures import ThreadPoolExecutor
from get import *
R="robotics/droid_raw/1.0.1/"
def meta(e):
    it,_=ls(e);n={i['name'].split('/')[-1]:(i['name'],int(i['size'])) for i in it};m=[v[0] for k,v in n.items() if k.startswith('metadata')]
    if not m or 'trajectory.h5' not in n or not 8e5<n['trajectory.h5'][1]<2.6e6:return None
    d=json.load(urllib.request.urlopen(B+"gresearch/"+urllib.parse.quote(m[0])));return e,n,d
def lab(l):
    rng=random.Random(l+"s");_,ds=ls(R+l+"/success/","/");rng.shuffle(ds)
    for d in ds[:12]:
        _,es=ls(d,"/")
        if len(es)<14:continue
        with ThreadPoolExecutor(8) as p:M=[m for m in p.map(meta,es[:40]) if m]
        G={}
        for m in M:G.setdefault(json.dumps([m[2].get('ext1_cam_extrinsics'),m[2].get('ext2_cam_extrinsics'),m[2].get('scene_id')]),[]).append(m)
        g=max(G.values(),key=len,default=[])
        if len(g)>=8:return l,g[:8]
    return l,[]
with ThreadPoolExecutor(6) as p:S=dict(p.map(lab,["AUTOLab","CLVR","GuptaLab","RAIL","REAL","RPL"]))
print({k:len(v) for k,v in S.items()})
J=[]
for l,g in S.items():
    for i,(e,n,d) in enumerate(g):
        w=str(d['wrist_cam_serial'])
        for k,(nm,sz) in n.items():
            if k.startswith('metadata') or k=='trajectory.h5' or (k.endswith('.mp4') and 'stereo' not in k):J.append((nm,f"se/{l}_{i}/{k}"))
with ThreadPoolExecutor(8) as p:list(p.map(lambda a:get(*a),J))
print('ok',len(J))
