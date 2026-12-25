import sys
from ana import *
D=rows();held='--held' in sys.argv
X=[]
for (ep,cam),e in D.items():
    lab=ep.split('_')[0]
    if (lab in DEV)==held or len(e)<2:continue
    a,b=e[0],e[1]
    if not(a.get('ok') and b.get('ok')):X.append(dict(ep=ep,cam=cam,w=None,ok=False));continue
    m=err(base(a['A'],b['A']),a['wrist']);l=err(base(a['cl'],b['cl']),a['wrist'])
    fp=730. if a['wrist'] else 530.;sf=.03 if a['wrist'] else .02
    g=lambda x:dict(nt=x['nt'],held=np.mean(x['held']<2.5),ft=abs(np.log(x['f']/fp))/sf,ct=np.abs((x['c']-[640,360])/10).max(),sdt=np.sqrt(np.diag(x['cov'])[3:6].sum())*1e3,sdr=np.degrees(np.sqrt(np.diag(x['cov'])[:3].sum())),tau=x['tau']*1e3,sdtau=np.sqrt(x['cov'][10,10])*1e3,rho=x['rho']*1e3,score=x['starts'][0][0])
    X.append(dict(ep=ep,cam=cam,w=a['wrist'],ok=True,mm=m[0],deg=m[1],lmm=l[0],ldeg=l[1],g=(g(a),g(b))))
if __name__=="__main__":
    K=[x for x in X if x['ok']];print(len(X),'cams',len(K),'solved')
    for w in (0,1):
        S=[x for x in K if x['w']==w];mm=np.array([x['mm'] for x in S]);print('wrist' if w else 'fixed',len(S),'median mm',np.median(mm).round(1),'deg',np.median([x['deg'] for x in S]).round(2),'log mm',np.median([x['lmm'] for x in S]).round(1),np.median([x['ldeg'] for x in S]).round(2),'bad>40',(mm>40).sum())
        for x in sorted(S,key=lambda x:-x['mm'])[:22 if not w else 14]:
            print(' ',x['ep'],x['cam'],round(x['mm']),round(x['deg'],1),*[ ' '.join(f"{k}{v:.2f}" if k=='held' or k=='score' else f"{k}{v:.1f}" for k,v in q.items()) for q in x['g']],sep=' | ')
