"""Read draft data from a private intake branch."""
import base64
import hashlib
from html.parser import HTMLParser
import io
import json
import re
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZipFile, ZipInfo

from draft_images import KIND, validate_manifest


API = "https://api.github.com/repos"
BRANCH = "trunkroom-intake"
PACKAGE_ID = r"[a-z0-9]+(?:-[a-z0-9]+)*"
IMAGE = r"[A-Za-z0-9_-]+\.webp"
PATH = re.compile(rf"inbox/({PACKAGE_ID})/(article\.json|article\.html|{IMAGE}\.b64)")
OBJECT_ID = re.compile(r"[0-9a-f]{40}")
MAX_IMAGE = 500_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class ArticleMarkup(HTMLParser):
    def handle_starttag(self, tag, attrs):
        if tag in {"script", "iframe", "object", "embed", "form", "svg", "math", "base", "meta", "link"}:
            raise ValueError("github_intake_active_markup")
        for name, value in attrs:
            normalized = re.sub(r"[\x00-\x20]", "", value or "").lower()
            if (name.startswith("on") or name in {"srcdoc", "srcset"}
                    or normalized.startswith(("javascript:", "vbscript:", "data:text/html", "data:image/svg+xml"))):
                raise ValueError("github_intake_active_attribute")

    def handle_comment(self, data):
        if re.match(r"\s*wp:(?:core/)?(?:shortcode|block)\b", data, re.I):
            raise ValueError("github_intake_dynamic_block")

    def handle_pi(self, data):
        raise ValueError("github_intake_processing_instruction")


class GitHubInbox:
    def __init__(self, token_file, repo="trunkroom-growth", branch=BRANCH, *, verify_private=False):
        if not isinstance(repo, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,99}", repo):
            raise ValueError("invalid_github_intake_repository")
        self.repository_url = f"{API}/kattun8969/{repo}"
        self.branch = branch
        self.verify_private = verify_private
        if token_file.is_symlink() or token_file.stat().st_mode & 0o077:
            raise ValueError("github_intake_token_permissions")
        self.token = token_file.read_text(encoding="ascii").strip()
        if not re.fullmatch(r"[A-Za-z0-9_]{20,255}", self.token):
            raise ValueError("github_intake_token_invalid")
        self.opener = build_opener(NoRedirect())

    def get(self, path, limit=4_000_000):
        return self.request(self.repository_url + "/git" + path, limit)

    def request(self, url, limit):
        request = Request(url, headers={
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer " + self.token,
            "X-GitHub-Api-Version": "2022-11-28",
        })
        with self.opener.open(request, timeout=35) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("github_intake_response_too_large")
        return json.loads(data)

    @staticmethod
    def object_id(value):
        if not isinstance(value, str) or not OBJECT_ID.fullmatch(value):
            raise ValueError("github_intake_invalid_object")
        return value

    def require_private(self):
        if self.request(self.repository_url, 65_536).get("visibility") != "private":
            raise ValueError("github_intake_repository_not_private")

    def packages(self):
        if self.verify_private:
            self.require_private()
        commit = self.object_id(self.get(f"/ref/heads/{self.branch}")["object"]["sha"])
        root = self.object_id(self.get(f"/commits/{commit}")["tree"]["sha"])
        listing = self.get(f"/trees/{root}?recursive=1")
        if listing.get("truncated") is not False:
            raise ValueError("github_intake_truncated_tree")
        packages = {}
        for entry in listing["tree"]:
            match = PATH.fullmatch(entry["path"])
            if not match or len(match[1]) > 90:
                continue
            files = packages.setdefault(match[1], {})
            files[match[2]] = entry
        return {name: files for name, files in sorted(packages.items()) if "article.json" in files}

    def blob(self, entry, limit):
        sha = self.object_id(entry.get("sha"))
        if (entry.get("type") != "blob" or entry.get("mode") != "100644"
                or type(entry.get("size")) is not int or not 0 < entry["size"] <= limit):
            raise ValueError("github_intake_invalid_file")
        response = self.get(f"/blobs/{sha}", limit * 2 + 1024)
        if response.get("encoding") != "base64":
            raise ValueError("github_intake_invalid_encoding")
        data = base64.b64decode(response["content"].replace("\n", ""), validate=True)
        header = f"blob {len(data)}\0".encode("ascii")
        if len(data) != entry["size"] or hashlib.sha1(header + data, usedforsecurity=False).hexdigest() != sha:
            raise ValueError("github_intake_blob_mismatch")
        return data

    @staticmethod
    def fingerprint(files):
        objects = [(name, entry["mode"], entry["type"], entry["sha"]) for name, entry in sorted(files.items())]
        return hashlib.sha256(json.dumps(objects, separators=(",", ":")).encode("ascii")).hexdigest()

    def ready_zip(self, files):
        if not 2 <= len(files) <= 14 or "article.json" not in files:
            raise ValueError("github_intake_invalid_files")
        manifest = json.loads(self.blob(files["article.json"], 65_536))
        if not isinstance(manifest, dict):
            raise ValueError("github_intake_invalid_manifest")
        images_only = manifest.get("kind") == KIND
        if images_only:
            self.require_private()
            validate_manifest(manifest)
        assets = manifest.get("assets")
        if not isinstance(assets, list) or len(assets) > 12:
            raise ValueError("github_intake_invalid_assets")
        names = []
        for item in assets:
            name = item.get("filename") if isinstance(item, dict) else None
            if not isinstance(name, str) or not re.fullmatch(IMAGE, name):
                raise ValueError("github_intake_invalid_asset_name")
            names.append(name)
        expected = {"article.json", *(name + ".b64" for name in names)}
        if not images_only:
            expected.add("article.html")
        if len(set(names)) != len(names) or set(files) != expected:
            raise ValueError("github_intake_manifest_file_mismatch")

        manifest["assets"] = sorted(assets, key=lambda item: item["filename"])
        if not images_only:
            body = self.blob(files["article.html"], 500_000)
            parser = ArticleMarkup()
            parser.feed(body.decode("utf-8"))
            parser.close()
        output = io.BytesIO()
        with ZipFile(output, "w") as archive:
            # Fixed ZIP metadata and uncompressed members make the package SHA stable
            # even if this host's version of zlib changes.
            if not images_only:
                archive.writestr(ZipInfo("article.html"), body)
            archive.writestr(ZipInfo("article.json"), json.dumps(manifest, ensure_ascii=False, sort_keys=True).encode("utf-8"))
            for name in sorted(names):
                encoded = self.blob(files[name + ".b64"], ((MAX_IMAGE + 2) // 3) * 4 + 2)
                decoded = base64.b64decode(encoded.rstrip(b"\r\n"), validate=True)
                if len(decoded) > MAX_IMAGE:
                    raise ValueError("github_intake_image_too_large")
                archive.writestr(ZipInfo(name), decoded)
        return output.getvalue()
