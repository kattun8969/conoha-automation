"""Opt-in publication for authorized articles from private site inboxes."""
import json
import io
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
from zipfile import ZipFile
from github_intake import NoRedirect


def eligible(site, settings, name, package):
    with ZipFile(io.BytesIO(package)) as z:
        doc = json.loads(z.read("article.json"))
    intent = doc.get("auto_publish", False)
    if type(intent) is not bool:
        raise ValueError("invalid_publish_intent")
    if not intent:
        return False
    if site not in {"minna", "mynewgear"} or doc.get("site") != site:
        raise ValueError("auto_publish_wrong_site")
    if not settings.get("publish_enabled") is True:
        raise ValueError("auto_publish_disabled")
    if (not name.startswith("release-") or
            re.search(r"(?:^|[-_])(test|smoke|preview|draft|demo)(?:[-_]|$)",
                      name + "-" + doc["slug"], re.I) or
            re.search(r"非公開|テスト原稿|公開禁止|確認用", doc["title"])):
        raise ValueError("auto_publish_test_or_unready")
    return True


class Identity(HTMLParser):
    def __init__(self, post_id):
        super().__init__()
        self.post_id = post_id
        self.matched = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "body" and f"postid-{self.post_id}" in (attrs.get("class") or "").split():
            self.matched = True
        if tag == "article" and attrs.get("id") == f"post-{self.post_id}":
            self.matched = True


def verify_public(domain, url, post_id):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or parsed.netloc != domain or
            not parsed.path.startswith("/") or parsed.path == "/" or
            parsed.query or parsed.fragment):
        raise ValueError("invalid_public_permalink")
    req = Request(url, headers={"User-Agent": "ConoHa-public-verifier",
                                "Cache-Control": "no-cache"})
    with build_opener(NoRedirect()).open(req, timeout=25) as response:
        if response.status != 200 or response.headers.get_content_type() != "text/html":
            raise ValueError("public_response_invalid")
        body = response.read(4_000_001)
    if len(body) > 4_000_000:
        raise ValueError("public_response_too_large")
    parser = Identity(post_id)
    parser.feed(body.decode("utf-8", errors="replace"))
    if not parser.matched:
        raise ValueError("public_post_identity_unverified")
