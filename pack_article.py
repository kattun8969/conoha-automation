"""Create an ingest-ready package from Gutenberg HTML and an image directory."""
import argparse
import json
from pathlib import Path
import re
import tempfile
import zipfile

from site_runtime import SITES, digest, unpack


def pack(site, slug, title, html, images, featured, output):
    body = html.read_text(encoding="utf-8")
    body = re.sub(
        r'(?<=["\x27])(?:\./)?images/([a-zA-Z0-9_-]+\.webp)',
        r'asset://\1',
        body,
    )
    body = re.sub(
        r'(?i)(<img\b[^>]*?\s+src\s*=\s*)(["\x27])(?:\./)?([a-zA-Z0-9_-]+\.webp)\2',
        r'\1\2asset://\3\2',
        body,
    )
    names = set(re.findall(r'asset://([a-zA-Z0-9_-]+\.webp)', body))
    if featured:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+\.webp", featured):
            raise ValueError("invalid_featured_image")
        names.add(featured)
    assets = {}
    for name in sorted(names):
        path = images / name
        if not path.is_file() or path.stat().st_size > 500_000:
            raise ValueError(f"missing_or_oversized_asset: {name}")
        assets[name] = path.read_bytes()
    body = body.encode()
    manifest = {"schema": 1, "status": "draft", "site": site, "slug": slug,
                "title": title, "sha256": digest(body),
                "assets": [{"filename": k, "sha256": digest(v)} for k, v in assets.items()]}
    if featured:
        manifest["featured_image"] = featured
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        directory = Path(folder)
        candidate = directory / "candidate.zip"
        with zipfile.ZipFile(candidate, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("article.html", body)
            archive.writestr("article.json", json.dumps(manifest, ensure_ascii=False))
            for name, data in assets.items():
                archive.writestr(name, data)
        unpack(candidate.read_bytes(), directory)
        # Exclusive creation preserves any prior package at the destination.
        with output.open("xb") as file:
            file.write(candidate.read_bytes())


def main():
    import os
    os.umask(0o077)
    p = argparse.ArgumentParser()
    p.add_argument("site", choices=SITES)
    p.add_argument("slug")
    p.add_argument("title")
    p.add_argument("html", type=Path)
    p.add_argument("images", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--featured")
    a = p.parse_args()
    if not a.output.name.endswith(".ready.zip"):
        p.error("output must end in .ready.zip")
    pack(a.site, a.slug, a.title, a.html, a.images, a.featured, a.output)


if __name__ == "__main__":
    main()
