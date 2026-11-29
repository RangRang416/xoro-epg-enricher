# #58: gesperrte Jellyfin-Einträge einzeln entsperren -> FullRefresh (ohne Ersetzen) -> wieder sperren.
import os,json,urllib.request,time,datetime
k=os.environ["K"]; base="http://192.168.2.9:8096"
LOG="/volume1/dvb-library/trailer_rollout_20261125.jsonl"
def req(p,m="GET",body=None):
    h={"X-Emby-Token":k}
    if body is not None: h["Content-Type"]="application/json"
    r=urllib.request.urlopen(urllib.request.Request(base+p,method=m,headers=h,data=json.dumps(body).encode() if body is not None else None),timeout=90); b=r.read(); return json.loads(b) if b else None
def log(d):
    d["zeit"]=datetime.datetime.now().strftime("%H:%M:%S"); open(LOG,"a").write(json.dumps(d,ensure_ascii=False)+"\n")
u=[x for x in req("/Users") if x.get("Policy",{}).get("IsAdministrator")][0]["Id"]
idx=[json.loads(l)["original"] for l in open("/volume1/dvb-library/trailer-backup-20261119/index.jsonl")]
maps={"/volume1/1/Filme":"/bestehende-filme","/volume1/1/Serien":"/bestehende-serien"}
def jf(p):
    for a,b in maps.items():
        if p.startswith(a): return b+p[len(a):]
    return p
items=req(f"/Users/{u}/Items?Recursive=true&IncludeItemTypes=Movie,Series&Fields=RemoteTrailers,Path")["Items"]
todo=[]; SKIPPED=[]
for o in idx:
    d=os.path.dirname(jf(o))
    hit=[i for i in items if (i.get("Path") or "")==d or (i.get("Path") or "").startswith(d+"/")]
    if hit and not hit[0].get("RemoteTrailers"):
        od=os.path.dirname(o)
        try: files=os.listdir(od)
        except Exception: files=[]
        vids=[f for f in files if f.lower().endswith((".mkv",".mp4",".avi",".m4v",".ts",".wmv")) and "sample" not in f.lower()]
        if any(os.path.splitext(v)[0]+".nfo" in files for v in vids):
            SKIPPED.append(od); continue
        todo.append(hit[0]["Id"])
todo=list(dict.fromkeys(todo))
import sys
LIMIT=int(sys.argv[1]) if len(sys.argv)>1 else 10
done=set()
if os.path.exists(LOG):
    for l in open(LOG):
        d=json.loads(l)
        if "id" in d: done.add(d["id"])
todo=[t for t in todo if t not in done]
SKIP={"RemoteTrailers","LockData","Etag","DateLastSaved","DateLastRefreshed","UserData"}
def snap(x): return {kk:vv for kk,vv in x.items() if kk not in SKIP}
log({"start":len(todo),"uebersprungen_konkurrenz_nfo":SKIPPED})
ok=fail=0
for n_i,iid in enumerate(todo):
    if n_i>=LIMIT: log({"pause":"Stichprobe nach %d"%LIMIT}); break
    if datetime.datetime.now().hour>=19: log({"abbruch":"19 Uhr"}); break
    a=req(f"/Users/{u}/Items/{iid}")
    vor=(a.get("Name"),a.get("ProductionYear"),a.get("Overview")); s_vor=snap(a)
    a["LockData"]=False; req(f"/Items/{iid}","POST",a)
    req(f"/Items/{iid}/Refresh?Recursive=false&MetadataRefreshMode=FullRefresh&ImageRefreshMode=None&ReplaceAllMetadata=false&ReplaceAllImages=false","POST")
    time.sleep(30)
    b=req(f"/Users/{u}/Items/{iid}")
    b["LockData"]=True; req(f"/Items/{iid}","POST",b)
    c=req(f"/Users/{u}/Items/{iid}")
    nach=(c.get("Name"),c.get("ProductionYear"),c.get("Overview"))
    s_nach=snap(c)
    diff=sorted(kk for kk in set(s_vor)|set(s_nach) if s_vor.get(kk)!=s_nach.get(kk))
    gleich = vor==nach and not diff
    n=len(c.get("RemoteTrailers") or [])
    log({"id":iid,"name":vor[0],"jahr":vor[1],"trailer":n,"unveraendert":gleich,"gesperrt":c.get("LockData"),
         **({} if gleich else {"vorher":vor[:2],"nachher":nach[:2],"geaenderte_felder":diff})})
    ok+= n>0; fail+= n==0
    if not gleich or not c.get("LockData"): log({"abbruch":"Metadaten geaendert oder Sperre fehlt","id":iid}); break
log({"fertig":True,"mit_trailer":ok,"ohne":fail})
