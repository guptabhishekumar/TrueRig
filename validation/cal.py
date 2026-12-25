from gate import *
def okeye(g,w,o):
    return g['nt']>=o['nt'] and g['held']>=o['held'] and g['ft']<=2.5 and g['ct']<=3.5 and g['sdt']<=o['sdt'] and g['sdr']<=1.0 and g['sdtau']<=3
O={0:dict(nt=100,held=.2,sdt=10),1:dict(nt=100,held=.05,sdt=15)}
def table(X,infl,fm,fd,ft,verbose=1):
    for w in (0,1):
        S=[x for x in X if x['ok'] and x['w']==w];A=[x for x in S if all(okeye(g,w,O[w]) for g in x['g'])]
        eyes=[g for x in S for g in x['g']];acc=np.mean([okeye(g,w,O[w]) for g in eyes])
        mm=np.array([x['mm'] for x in A]);dg=np.array([x['deg'] for x in A]);lm=np.array([x['lmm'] for x in A]);ld=np.array([x['ldeg'] for x in A])
        hm=np.array([np.sqrt(sum((infl*g['sdt'])**2+fm**2 for g in x['g']))*1.96 for x in A]);hd=np.array([np.sqrt(sum((infl*g['sdr'])**2+fd**2 for g in x['g']))*1.96 for x in A])
        dt=np.array([abs(x['g'][0]['tau']-x['g'][1]['tau']) for x in A]);ht=np.array([np.sqrt(sum((infl*g['sdtau'])**2+ft**2 for g in x['g']))*1.96 for x in A])
        print('wrist' if w else 'fixed',f"pairs {len(S)} kept {len(A)} eyes kept {acc:.2f} | mm med {np.median(mm):.1f} p90 {np.percentile(mm,90):.1f} max {mm.max():.0f} | deg med {np.median(dg):.2f} p90 {np.percentile(dg,90):.2f} | log mm {np.median(lm):.1f} p90 {np.percentile(lm,90):.1f} deg {np.median(ld):.2f} p90 {np.percentile(ld,90):.2f} | cover mm {np.mean(mm<hm):.2f} deg {np.mean(dg<hd):.2f} tau {np.mean(dt<ht):.2f} | half mm med {np.median(hm)/1.41:.0f} deg {np.median(hd)/1.41:.2f} tau {np.median(ht)/1.41:.1f} | tauLR med {np.median(dt):.2f} p95 {np.percentile(dt,95):.1f}")
        if verbose:
            for x,h,k in zip(A,hm,hd):
                if x['mm']>h or x['deg']>k:print('   out',x['ep'],x['cam'],round(x['mm']),round(h),round(x['deg'],1),round(k,1))
    T=np.array([g['tau'] for x in X if x['ok'] for g in x['g'] if okeye(g,x['w'],O[x['w']])]);print('tau all kept eyes',len(T),np.median(T).round(1),'p5-95',np.percentile(T,[5,95]).round(1),'within 5 of 41:',np.mean(abs(T-41)<5).round(3),'within 10',np.mean(abs(T-41)<10).round(3))
if __name__=="__main__":
    for i in (2.5,):
        print('INFL',i);table(X,i,4,.45,1.5,i==2.5)
