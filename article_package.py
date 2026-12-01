"""Validate local article packages before any WordPress write."""
import json
import re
import hashlib
from pathlib import Path

def validate(directory):
    root=Path(directory).resolve()
    manifest=root/"article.json"
    if manifest.stat().st_size>65536:
        raise ValueError("manifest too large")
    item=json.loads(manifest.read_text(encoding="utf-8"))
    if item.get("schema")!=1 or item.get("status")!="draft":
        raise ValueError("draft schema required")
    slug=item.get("slug","")
    if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*",slug) or len(slug)>90:
        raise ValueError("invalid slug")
    title=item.get("title","")
    if not isinstance(title,str) or not 1<=len(title)<=200 or any(c in title for c in "\r\n\x00"):
        raise ValueError("invalid title")
    def checked(name, limit, digest):
        if not isinstance(name,str) or not re.fullmatch(r"[A-Za-z0-9_.-]+",name) or name in (".",".."):
            raise ValueError("invalid filename")
        p=root/name
        if p.is_symlink() or not p.is_file() or p.stat().st_size>limit:
            raise ValueError("invalid file")
        b=p.read_bytes()
        if hashlib.sha256(b).hexdigest()!=digest:
            raise ValueError("hash mismatch")
        return b
    body=checked("article.html",500000,item.get("sha256")).decode("utf-8")
    if not body.strip() or re.search(r"<\s*(script|iframe|object|embed|form)\b|\son[a-z]+\s*=",body,re.I):
        raise ValueError("unsafe or empty HTML")
    assets=item.get("assets",[])
    if not isinstance(assets,list) or len(assets)>12:
        raise ValueError("invalid assets")
    seen=set()
    for a in assets:
        name=a["filename"]
        if name in seen or not name.lower().endswith(".webp"):
            raise ValueError("duplicate or unsupported asset")
        seen.add(name)
        b=checked(name,500000,a["sha256"])
        if len(b)<16 or b[:4]!=b"RIFF" or b[8:12]!=b"WEBP":
            raise ValueError("not WebP")
    return {"slug":slug,"title":title,"assets":len(assets),"status":"validated_not_written"}

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("directory")
    a=p.parse_args()
    print(json.dumps(validate(a.directory),ensure_ascii=False))
