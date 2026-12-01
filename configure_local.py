"""Local credential installation and read-only checks; never print secrets."""
import os, json, getpass, urllib.request, urllib.error, pathlib, re
os.umask(0o077)
HOME=pathlib.Path.home()
def save(path,value):
    path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    if path.exists(): raise ValueError("already exists; not overwritten")
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f: f.write(value)
def request(url,token):
    req=urllib.request.Request(url,headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","User-Agent":"conoha-local"})
    with urllib.request.urlopen(req,timeout=20) as r: return json.load(r)
def main():
    base=HOME/"automation-common"/"private"
    for site in ("trunkroom","mynewgear","minna"):
        root=HOME/(site+"-system")/"config"
        print("\n"+site)
        for filename,label in (("github-report.token","GitHub reporting token"),("gemini.key","Gemini API key")):
            path=root/filename
            if path.exists(): print(label+": already present"); continue
            v=getpass.getpass(label+" (Enter to skip): ").strip()
            if not v: continue
            if filename=="github-report.token":
                try:
                    request("https://api.github.com/user",v)
                except Exception as e:
                    print("Token check failed: "+type(e).__name__); continue
            save(path,v+"\n")
            print(label+": stored (write permission not verified)" if filename=="github-report.token" else label+": stored (API not called)")
        target=root/"google-service-account.json"
        if target.exists(): print("Google credential: already present"); continue
        source=input("Local Google service account JSON path (Enter to skip): ").strip()
        if source:
            try:
                doc=json.loads(pathlib.Path(source).expanduser().read_text())
                if doc.get("type")!="service_account" or not all(doc.get(k) for k in ("client_email","private_key","project_id")): raise ValueError()
                save(target,json.dumps(doc)+"\n")
                print("Google credential: stored; resource permissions not verified")
            except Exception as e: print("Google credential not installed: "+type(e).__name__)
    print("Finished. No cron or WordPress changes.")
if __name__=="__main__": main()
