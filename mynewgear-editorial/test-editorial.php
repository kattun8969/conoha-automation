<?php
// Exercise editorial logic with WordPress core's actual tokenizer and mock data.
function wp_kses_uri_attributes() { return ['href', 'src']; }
function _wp_can_use_pcre_u() { return true; }
function wp_parse_url($url, $component = -1) { return parse_url($url, $component); }
function wp_check_invalid_utf8($value) { return $value; }
function esc_url($url) { return htmlspecialchars($url, ENT_QUOTES); }
function serialize_block_attributes($value) { return json_encode($value, JSON_UNESCAPED_SLASHES); }
function get_post($id) { return (object) ['ID' => $id, 'post_type' => 'pochipps', 'post_status' => 'publish', 'post_title' => 'BOSS BD-2 Blues Driver']; }
function shortcode_exists($name) { return $name === 'pochipp'; }
function do_shortcode($code) {
    return '<div class="pochipp-box"><img src="https://images.example/bd-2.jpg"><a href="https://af.moshimo.com/af/c/click?a_id=100&amp;p_id=200&amp;pc_id=300">楽天</a></div>';
}
$core = ($argv[1] ?? '') . '/wp-includes';
require $core . '/utf8.php';
require $core . '/class-wp-token-map.php';
require $core . '/html-api/class-wp-html-tag-processor.php';
foreach (glob($core . '/html-api/*.php') as $path) require_once $path;
require __DIR__ . '/mynewgear_editorial.php';

function expect($condition, $reason) {
    if (!$condition) throw new RuntimeException($reason);
}

function rejects($callback, $reason) {
    try {
        $callback();
        throw new LogicException('Unexpected success');
    } catch (RuntimeException $error) {
        expect($error->getMessage() === $reason, $error->getMessage());
    }
}

$old_image = 'https://mynewgear.cyou/wp-content/uploads/old.webp';
$new_image = 'https://mynewgear.cyou/wp-content/uploads/new.webp';
$original = '<p>既存本文</p><!-- wp:block {"ref":44} /-->'
    . '<a href="https://shop.example/">既存広告</a>'
    . '<!-- wp:image {"id":12} --><figure><img src="' . $old_image
    . '" class="wp-image-12" srcset="old.webp 2x"></figure><!-- /wp:image -->';
$before = ['post_title' => 'タイトル', 'post_status' => 'publish', 'post_name' => 'my-post',
    'post_content' => $original, 'featured' => 50, 'url' => 'https://mynewgear.cyou/my-post'];
$request = [
    'job' => ['section' => 'gear', 'products' => ['boss-bd-2'], 'require_affiliate' => true],
    'body' => '<section id="gear"><h2>新しい音作り</h2></section>',
    'master' => ['products' => [['key' => 'boss-bd-2', 'name' => 'BOSS BD-2 Blues Driver', 'pochipp_id' => 1293]]],
    'asset_files' => [], 'job_sha' => str_repeat('a', 64),
];
$plan = mng_plan($request, $before, false);
$after = $plan['after'];
expect(str_starts_with($after['post_content'], $original), 'Preserve existing HTML including ad block');
expect(str_contains($after['post_content'], '[pochipp id="1293"]'), 'Render Pochipp reference');
expect($after['featured'] === 50 && $after['url'] === $before['url'], 'Preserve thumbnail and permalink');
expect(count($plan['proof']['affiliate_urls']) === 1, 'Detect a rendered tracked affiliate URL');
expect(count($plan['proof']['rendered_images']) === 1, 'Verify rendered product image');
expect(mng_affiliate_provider('https://h.accesstrade.net/sp/cc?rk=1&url=https%3A%2F%2Fwww.soundhouse.co.jp') === 'accesstrade', 'Detect AccessTrade');
expect(!mng_affiliate_provider('https://www.amazon.co.jp/s?k=boss'), 'Reject normal Amazon link');
expect(!mng_affiliate_provider('https://example.net/af/c/click?a_id=1&p_id=1&pc_id=1'), 'Reject unknown affiliate provider');
$overlay = mng_plan($request, $after, false);
expect(substr_count($overlay['after']['post_content'], 'id="gear"') === 1, 'Replace identical managed section only once');
$request['job'] = [];
rejects(static fn() => mng_plan($request, $before, false), 'existing_links_would_be_lost');
$updated = mng_image_replacements($original, [$old_image => 'new.webp'],
    ['new.webp' => ['id' => 19, 'url' => $new_image]]);
expect(str_contains($updated, '"id":19') && str_contains($updated, 'wp-image-19'), 'Update Gutenberg attachment ID');
expect(mng_refs($updated)['images'] === [$new_image] && !str_contains($updated, 'srcset'), 'Replace original URL and stale responsive sizes');
expect(mng_refs($updated)['links'] === mng_refs($original)['links'], 'Preserve existing links on image substitution');
$modified = $after;
$modified['post_title'] = '同時に保存された別の変更';
expect(!mng_partial($modified, $before, $after), 'Retain an independent editorial change during recovery');
expect(mng_partial(array_replace($before, ['featured' => $after['featured']]), $before, $after), 'Recover after an interrupted write');
function home_url() { return 'https://' . $GLOBALS['editorial_test_host']; }
function site_url() { return home_url(); }
function current_user_can($capability) { return false; }
function scoped_queue_request($site) {
    $mng_request = ['site' => $site];
    mng_job($mng_request);
}
foreach (MNG_DOMAINS as $site => $host) {
    $GLOBALS['editorial_test_host'] = $host;
    rejects(static fn() => scoped_queue_request($site), 'governance_migration_hold');
    $GLOBALS['mng_request'] = ['site' => $site];
    expect(mng_domain() === $host, 'Resolve site from the scoped WP-CLI request');
}
$GLOBALS['editorial_test_host'] = 'mynewgear.cyou';
rejects(static fn() => scoped_queue_request('minna'), 'governance_migration_hold');
echo "Editorial checks passed.\n";
