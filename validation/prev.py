from cal import *
from truerig.audit import spread,judge
from truerig.solver import Camera
out=[]
for (ep,cam),e in D.items():
    lab=ep.split('_')[0];a=e.get(0)
    if not a or not a.get('ok'):out.append((ep,cam,None));continue
    x=dict(w=a['wrist'])
    fp=730. if a['wrist'] else 530.;sf=.03 if a['wrist'] else .02
    g=dict(nt=a['nt'],held=np.mean(a['held']<2.5),ft=abs(np.log(a['f']/fp))/sf,ct=np.abs((a['c']-[640,360])/10).max(),sdt=np.sqrt(np.diag(a['cov'])[3:6].sum())*1e3,sdr=np.degrees(np.sqrt(np.diag(a['cov'])[:3].sum())),sdtau=np.sqrt(a['cov'][10,10])*1e3)
    if not okeye(g,int(a['wrist']),O[int(a['wrist'])]):out.append((ep,cam,None));continue
    A=a['A'];P=(a['tipY']-A[:3,3])@A[:3,:3]
    f=dict(cam=Camera(A,a['f'],a['c'],0,a['tau'],a['rho']),cov=a['cov']);h=spread(f,P);off=np.sqrt((a['tip_mm']**2).mean())
    fair=np.minimum(a['held'],a['held_log'])<2.5
    out.append((ep,cam,dict(lab=lab,w=a['wrist'],off=off,half=h['place_mm'],v=judge(off,h['place_mm'],20),gap=pose_gap(inverse(a['cl']),inverse(A)),px=np.median(a['tip_px']),e1=np.median(np.minimum(a['held'][fair],99)),e0=np.median(np.minimum(a['held_log'][fair],99)))))
pickle.dump(out,open('prev.pkl','wb'))
K=[o for o in out if o[2]]
print('cams',len(out),'answered',len(K))
for w in (False,True):
    S=[o[2] for o in K if o[2]['w']==w];o=np.array([s['off'] for s in S]);print('wrist' if w else 'fixed',len(S),{v:sum(s['v']==v for s in S) for v in('pass','fail','unsure')},'median off',np.median(o).round(0),'>20',np.mean(o>20).round(2),'>50',np.mean(o>50).round(2),'>100',np.mean(o>100).round(2),'px med',np.median([s['px'] for s in S]).round(0),'half med',np.median([s['half'] for s in S]).round(1),'unseen px log',np.median([s['e0'] for s in S]).round(2),'found',np.median([s['e1'] for s in S]).round(2))
S=[(o[0],o[1],o[2]) for o in K if o[2]['gap'][1]>150];print('flipped',[(a,b,round(c['gap'][1])) for a,b,c in S])
from collections import defaultdict as dd
L=dd(list)
for o in K:
    if not o[2]['w']:L[o[2]['lab']].append(o[2]['off'])
print({k:(len(v),int(np.median(v)),round(np.mean(np.array(v)>50),2)) for k,v in L.items()})
