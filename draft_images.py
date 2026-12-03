"""Manifest validation and ZIP creation for draft-only image updates."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import re
from urllib.parse import urlsplit
from zipfile import ZipFile, ZipInfo

NAMES = {"cover.webp", "position.webp", "station-map.webp", "minimum-card.webp", "recommended-card.webp"}
KIND = "draft-images"


def validate_manifest(doc):
    if (not isinstance(doc, dict) or set(doc) - {"kind", "schema", "site", "post_id", "slug", "assets"}
            or doc.get("kind") != KIND or doc.get("schema") != 1 or doc.get("site") != "trunkroom"):
        raise ValueError("invalid_image_manifest")
    post_id, slug = doc.get("post_id"), doc.get("slug")
    if ((post_id is None) == (slug is None)
            or post_id is not None and (type(post_id) is not int or not 1 <= post_id <= 2**53 - 1)
            or slug is not None and (not isinstance(slug, str) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug) or len(slug) > 90)):
        raise ValueError("invalid_image_target")
    assets = doc.get("assets")
    if not isinstance(assets, list) or not 1 <= len(assets) <= len(NAMES):
        raise ValueError("invalid_image_assets")
    names = set()
    for item in assets:
        if not isinstance(item, dict) or set(item) - {"filename", "sha256", "link", "replace_src", "replace_alt"}:
            raise ValueError("invalid_image_asset")
        name, sha = item.get("filename"), item.get("sha256")
        if (not isinstance(name, str) or name not in NAMES or name in names
                or not isinstance(sha, str) or not re.fullmatch(r"[a-f0-9]{64}", sha)):
            raise ValueError("invalid_image_asset")
        names.add(name)
        if name == "cover.webp":
            if "link" in item or "replace_src" in item or "replace_alt" in item:
                raise ValueError("cover_is_featured_only")
            continue
        link = item.get("link")
        if not isinstance(link, str) or not re.fullmatch(r"https://[a-z0-9.-]+/[A-Za-z0-9/_-]+/?", link):
            raise ValueError("invalid_image_link")
        url = urlsplit(link)
        host = url.hostname.removeprefix("www.")
        if name.endswith("-card.webp"):
            paths = {
                "japantrunkroom.com": r"(?:/[^/]+)*/b-[0-9]+/?",
                "kase3535.com": r"/[a-z0-9-]+/[a-z0-9-]+/[0-9]+/?",
                "hello-storage.com": r"/[a-z0-9-]+/[a-z0-9-]+/detail/[0-9]+/?",
                "spalab-chintai.uk-corp.co.jp": r"/detail/[0-9]+/?",
            }
        else:
            paths = {"japantrunkroom.com": r"(?:/[^/]+)*/[^/]+-st/?"}
        if host not in paths or not re.fullmatch(paths[host], url.path):
            raise ValueError("invalid_image_link_role")
        if "replace_src" in item and (not isinstance(item["replace_src"], str)
                or not re.fullmatch(r"https://trunkroom-navi\.click/wp-content/uploads/[A-Za-z0-9/._%-]+", item["replace_src"])):
            raise ValueError("invalid_image_replace_src")
        if "replace_alt" in item and ("replace_src" not in item or not isinstance(item["replace_alt"], str)
                or len(item["replace_alt"]) > 300):
            raise ValueError("invalid_image_replace_alt")
    return names


def validate_files(doc, folder):
    for item in doc["assets"]:
        data = (folder / item["filename"]).read_bytes()
        if (len(data) < 16 or data[:4] != b"RIFF" or data[8:12] != b"WEBP"
                or int.from_bytes(data[4:8], "little") != len(data) - 8
                or hashlib.sha256(data).hexdigest() != item["sha256"]):
            raise ValueError("image_media_hash_or_format")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if not args.output.name.endswith(".ready.zip"):
        parser.error("output must end in .ready.zip")
    doc = json.loads(args.manifest.read_bytes())
    assets = doc.get("assets", [])
    for item in assets:
        name = item.get("filename")
        if name not in NAMES:
            raise ValueError("invalid_image_asset")
        source = args.manifest.parent / name
        if not source.is_file() or source.stat().st_size > 500_000:
            raise ValueError("missing_or_oversized_image")
        item["sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
    names = validate_manifest(doc)
    doc["assets"].sort(key=lambda item: item["filename"])
    validate_files(doc, args.manifest.parent)
    output = io.BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(ZipInfo("article.json"), json.dumps(doc, sort_keys=True).encode())
        for name in sorted(names):
            archive.writestr(ZipInfo(name), (args.manifest.parent / name).read_bytes())
    with args.output.open("xb") as file:
        file.write(output.getvalue())


if __name__ == "__main__":
    main()
