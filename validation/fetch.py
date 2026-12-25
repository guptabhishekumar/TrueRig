import json
from concurrent.futures import ThreadPoolExecutor
from get import *
P=json.load(open("picks.json"));J=[]
for i in range(8):
    for l,L in P.items():
        if i<len(L):
            e=L[i];d="ep/%s_%d/"%(l,i)
            for n in e['files']:
                if 'stereo' in n or n=='trajectory.h5' or 'metadata' in n:J.append((e['prefix']+('recordings/MP4/' if n.endswith('mp4') else '')+n,d+n))
with ThreadPoolExecutor(8) as p:list(p.map(lambda a:get(*a),J))
open("ep/done","w").write("ok")
