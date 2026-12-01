#!/usr/bin/env python3
"""Read-only WordPress connection probe. No credentials in source."""
import argparse
import json
import os
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

def probe(domain, phar):
    if not domain or any(c not in "abcdefghijklmnopqrstuvwxyz0123456789.-" for c in domain) or "/" in domain:
        raise ValueError("invalid domain")
    root=(Path.home()/"public_html").resolve()
    path=(root/domain).resolve()
    if path.parent != root or not (path/"wp-config.php").is_file():
        raise ValueError("unexpected WordPress path")
    r=subprocess.run(["php",str(phar),"--path="+str(path),"--skip-plugins","--skip-themes","option","get","siteurl"],capture_output=True,text=True,timeout=45)
    if r.returncode:
        return {"domain":domain,"status":"wp_cli_failed","exit":r.returncode}
    u=urlsplit(r.stdout.strip())
    return {"domain":domain,"status":"ok" if u.scheme in ("http","https") and u.hostname==domain else "url_mismatch"}

def main():
    os.umask(0o077)
    p=argparse.ArgumentParser()
    p.add_argument("--phar",type=Path,required=True)
    p.add_argument("domains",nargs="+")
    a=p.parse_args()
    failed=False
    for domain in a.domains:
        try: result=probe(domain,a.phar.resolve())
        except Exception as e: result={"domain":domain,"status":type(e).__name__}
        print(json.dumps(result))
        failed |= result["status"]!="ok"
    return int(failed)

if __name__=="__main__":
    raise SystemExit(main())
