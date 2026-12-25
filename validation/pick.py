import random,json
from concurrent.futures import ThreadPoolExecutor
from get import *
R="robotics/droid_raw/1.0.1/"
def lab(l):
    rng=random.Random(l);out=[];used=set()
    _,ds=ls(R+l+"/success/","/");rng.shuffle(ds)
    for d in ds*3:
        if len(out)>=8:break
        _,es=ls(d,"/")
        es=[e for e in es if e not in used]
        if not es:continue
        e=rng.choice(es);used.add(e);it,_=ls(e);n={i['name'].split('/')[-1]:int(i['size']) for i in it}
        st=[k for k in n if k.endswith('-stereo.mp4')]
        if n.get('trajectory.h5') and len(st)>=2 and 8e5<n['trajectory.h5']<2.6e6 and sum(n[k] for k in st)<1.6e8:out.append(dict(prefix=e,files=n))
    return l,out
with ThreadPoolExecutor(13) as p:P=dict(p.map(lab,"AUTOLab CLVR GuptaLab ILIAD IPRL IRIS PennPAL RAD RAIL REAL RPL TRI WEIRD".split()))
json.dump(P,open("picks.json","w"));print({k:len(v) for k,v in P.items()},sum(v for L in P.values() for e in L for k,v in e['files'].items() if 'stereo' in k)/1e9,'GB')
