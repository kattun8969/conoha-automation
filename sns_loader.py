"""Load only the hash-pinned SNS runtime from the existing private intake repo."""
import hashlib
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError

BUNDLE_REF="09dd8b2dbf8102fb9214cd7c33a86c55d52998d6"
BUNDLE_SHA256="d8cb376efb3fab5800612c7fcfda9296d79e20add55d0fd38dc2a96312cc39e7"
FILES={"sns_dispatch.py","threads_sns.py","pinterest_rss.py","pinterest_rss_metrics.py","pinterest_client.py"}

def verified(raw):
    if not isinstance(raw,bytes) or hashlib.sha256(raw).hexdigest()!=BUNDLE_SHA256:
        raise ValueError("sns_bundle_hash")
    doc=json.loads(raw)
    if not isinstance(doc,dict) or set(doc)!=FILES or not all(isinstance(v,str) for v in doc.values()):
        raise ValueError("sns_bundle_schema")
    return doc

def private_write(path,data):
    if path.is_symlink():raise ValueError("sns_bundle_symlink")
    if path.exists():
        if not path.is_file() or path.stat().st_mode&0o077 or path.read_bytes()!=data:
            raise ValueError("sns_bundle_cache_mismatch")
        return
    with path.open("xb") as f:
        os.chmod(path,0o600)
        f.write(data);f.flush();os.fsync(f.fileno())

def run(github,ref,site,base,ensure_active):
    try:
        queue=json.loads(github.file("dispatch/sns/jobs.json",ref,65_536))
    except HTTPError as error:
        if error.code==404:return
        raise
    ensure_active(site,base)
    root=site.state/"sns-pinned"
    if root.is_symlink():raise ValueError("sns_cache_symlink")
    root.mkdir(mode=0o700,exist_ok=True)
    if root.stat().st_mode&0o077:raise ValueError("sns_cache_permissions")
    folder=root/BUNDLE_SHA256
    if folder.is_symlink():raise ValueError("sns_cache_symlink")
    folder.mkdir(mode=0o700,exist_ok=True)
    if folder.stat().st_mode&0o077:raise ValueError("sns_cache_permissions")
    source=folder/"bundle.json"
    if source.is_symlink():raise ValueError("sns_bundle_symlink")
    raw=source.read_bytes() if source.exists() else github.file("dispatch/sns/runtime-bundle.json",BUNDLE_REF,65_536)
    doc=verified(raw)
    private_write(source,raw)
    for filename,content in doc.items():
        private_write(folder/filename,content.encode("utf-8"))
    # A new dispatcher process is started each cron invocation; don't import .pyc.
    sys.dont_write_bytecode=True
    sys.path.insert(0,str(folder))
    try:
        if any(Path(n).stem in sys.modules for n in FILES):raise ValueError("sns_module_collision")
        # Do not accept bytecode left by an earlier run or an untrusted path.
        if (folder/"__pycache__").exists():raise ValueError("sns_bytecode_cache")
        import sns_dispatch
        sns_dispatch.run_queue(queue,github,ref,site,base,ensure_active)
    finally:
        sys.path.remove(str(folder))
