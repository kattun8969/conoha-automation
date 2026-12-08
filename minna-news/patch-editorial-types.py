"""Prepare explicit post-type support against the deployed runtime; fail on drift."""
from pathlib import Path
import argparse

def replace_once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("runtime_source_mismatch")
    return s.replace(old, new, 1)

def prepare(root):
    py = root / "mynewgear-editorial/mynewgear_editorial.py"
    php = root / "mynewgear-editorial/mynewgear_editorial.php"
    a, b = py.read_text(), php.read_text()
    a = replace_once(a, '"require_affiliate", "approved"', '"require_affiliate", "approved", "post_type"')
    a = replace_once(a, '    post_id = job.get("post_id")', '''    post_id = job.get("post_id")
    kind = job.get("post_type", "page" if action == "rewrite_top" else "post")
    if kind not in ("post", "page", "minna_machine"):
        raise ValueError("job_post_type")
    if kind != "post" and (not private or job.get("approved") is not True or action not in ("rewrite", "edit_draft", "rewrite_top")):
        raise ValueError("job_post_type_authorization")
    if kind == "minna_machine" and site != "minna":
        raise ValueError("job_post_type_site")
    if action == "rewrite_top" and kind != "page":
        raise ValueError("job_top_type")''')
    b = replace_once(b, "    mng_require($post && $post->post_type === ($top ? 'page' : 'post'), 'post_missing');", """    $kind = $GLOBALS['mng_request']['job']['post_type'] ?? ($top ? 'page' : 'post');
    mng_require(in_array($kind, ['post','page','minna_machine'], true), 'unsupported_post_type');
    mng_require($kind !== 'minna_machine' || mng_domain() === 'kajiplus.info', 'site_post_type_mismatch');
    mng_require($post && $post->post_type === $kind, 'post_missing');
    if ($kind === 'page' && !$top) mng_require((int)get_option('page_on_front') !== $id, 'front_page_requires_rewrite_top');""")
    b = replace_once(b, "WHERE post_type IN ('post','page') AND post_name IN (%s,%s) LIMIT 3\",\n        $slug, $slug . '__trashed'", "WHERE post_type = %s AND post_name IN (%s,%s) LIMIT 3\",\n        $job['post_type'] ?? ($job['action'] === 'rewrite_top' ? 'page' : 'post'), $slug, $slug . '__trashed'")
    compile(a, str(py), "exec")
    return [(py,a),(php,b)]

if __name__ == "__main__":
    p=argparse.ArgumentParser()
    p.add_argument("runtime",type=Path)
    p.add_argument("output",type=Path)
    args=p.parse_args()
    files=prepare(args.runtime)
    args.output.mkdir(parents=True,exist_ok=False)
    for path, content in files:
        (args.output/path.name).write_text(content)
