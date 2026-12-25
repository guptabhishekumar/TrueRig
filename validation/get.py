import sys,json,urllib.request,urllib.parse,os
B="https://storage.googleapis.com/"
def ls(prefix,delim=None):
    out=[];pre=[];tok=None
    while True:
        q={"prefix":prefix,"maxResults":1000,"fields":"items(name,size),prefixes,nextPageToken"}
        if delim:q["delimiter"]=delim
        if tok:q["pageToken"]=tok
        d=json.load(urllib.request.urlopen(B+"storage/v1/b/gresearch/o?"+urllib.parse.urlencode(q)))
        out+=d.get("items",[]);pre+=d.get("prefixes",[]);tok=d.get("nextPageToken")
        if not tok:return out,pre
def get(name,dst):
    if os.path.exists(dst):return dst
    os.makedirs(os.path.dirname(dst),exist_ok=True)
    urllib.request.urlretrieve(B+"gresearch/"+urllib.parse.quote(name),dst+".part");os.rename(dst+".part",dst);return dst
def episode(prefix):
    items,_=ls(prefix); key=prefix.strip("/").split("/"); d="data/"+key[3]+"__"+key[-1].replace(":","-")
    for it in items:
        n=it["name"]
        if n.endswith("trajectory.h5") or "metadata" in n or (n.endswith(".mp4") and "stereo" not in n):
            get(n,d+"/"+n.split("/")[-1])
    return d
if __name__=="__main__":
    for p in sys.argv[1:]:print(episode(p))
