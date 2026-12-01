"""Check configured credentials without printing tokens or private keys."""
import json, pathlib, urllib.request, urllib.error, os
os.umask(0o077)
SITES={"trunkroom":"trunkroom-growth","mynewgear":"mynewgear","minna":"slot-intelligence-demo"}
def get(url,headers):
    try:
        with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=20) as r:
            return r.status,json.load(r)
    except urllib.error.HTTPError as e: return e.code,{}
    except Exception: return 0,{}
def main():
    for site,repo in SITES.items():
        root=pathlib.Path.home()/(site+"-system")/"config"
        result={"site":site}
        try:
            token=(root/"github-report.token").read_text().strip()
            code,data=get("https://api.github.com/repos/kattun8969/"+repo,{"Authorization":"Bearer "+token,"User-Agent":"conoha-check","Accept":"application/vnd.github+json"})
            result["github_repo_read"]=code
        except Exception: result["github_repo_read"]="missing_or_unreadable"
        try:
            key=(root/"gemini.key").read_text().strip()
            code,_=get("https://generativelanguage.googleapis.com/v1beta/models?pageSize=1",{"x-goog-api-key":key})
            result["gemini_model_list"]=code
        except Exception: result["gemini_model_list"]="missing_or_unreadable"
        try:
            p=root/"google-service-account.json"
            doc=json.loads(p.read_text())
            result["google_json_valid"]=doc.get("type")=="service_account" and all(doc.get(k) for k in ("client_email","private_key","project_id"))
            result["google_file_private"]=(p.stat().st_mode & 0o077)==0
            result["google_email"]=doc.get("client_email")
        except Exception: result["google_json_valid"]=False
        print(json.dumps(result,ensure_ascii=False))
if __name__=="__main__": main()
