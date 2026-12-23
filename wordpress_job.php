<?php
// Executed by WP-CLI against the locally configured site.
$mode = $args[0];
$input = json_decode(file_get_contents($args[1]), true, 32, JSON_THROW_ON_ERROR);
function conoha_fail($code) { WP_CLI::error($code); }
function conoha_reply($data) { WP_CLI::line('CONOHA: ' . wp_json_encode($data)); }
if (wp_parse_url(get_option('siteurl'), PHP_URL_HOST) !== $input['domain']) {
    conoha_fail('site_mismatch');
}
if ($mode === 'check') {
    conoha_reply(['status' => 'ok']);
    return;
}
if (!current_user_can('edit_posts') || !current_user_can('upload_files') || !current_user_can('unfiltered_html')) {
    conoha_fail('wordpress_user_capability');
}
function conoha_news_category($post) {
    if (wp_parse_url(home_url(), PHP_URL_HOST) !== 'kajiplus.info' || $post->post_type !== 'post'
        || !preg_match('/^slot-news-[0-9]{8}(?:-[a-z0-9-]+)?$/D', $post->post_name)) return;
    $term = get_term_by('slug', 'industry-news', 'category');
    if (!$term) {
        $created = wp_insert_term('業界ニュース', 'category', ['slug'=>'industry-news']);
        $term = is_wp_error($created) ? get_term_by('slug','industry-news','category') : get_term($created['term_id'],'category');
    }
    if (!$term || is_wp_error($term)) conoha_fail('news_category_missing');
    if (!has_category((int)$term->term_id, $post->ID)) {
        $result = wp_set_post_categories($post->ID, [(int)$term->term_id], true);
        if (is_wp_error($result) || !has_category((int)$term->term_id, $post->ID)) conoha_fail('news_category_assignment_failed');
    }
}
// Existing regional category; do not create arbitrary taxonomy terms.
function conoha_area_post($title) {
    return wp_parse_url(home_url(), PHP_URL_HOST) === 'trunkroom-navi.click'
        && preg_match('/駅周辺で安いトランクルームはどこ？料金比較＆おすすめ[0-9]+選/u', $title);
}
// Owner-requested area template gate, only before creating a new public area post.
// Existing public articles remain available while corrected. Other sites are unchanged.
function conoha_require_area_template($post) {
    if (wp_parse_url(home_url(), PHP_URL_HOST) !== 'trunkroom-navi.click'
        || !preg_match('/駅(?:周辺|近く).*トランクルーム/u', $post->post_title)) return;
    if (!conoha_area_post($post->post_title)) conoha_fail('area_template_title');
    $body = $post->post_content;
    foreach ([1804,285,294,293,292] as $block) {
        if (!preg_match('/<!--\s*wp:sgb\/content-block\s+\{[^}]*"contentBlockId"\s*:\s*' . $block . '(?![0-9])[^}]*\}\s*\/-->/u', $body))
            conoha_fail('area_template_shared_block');
    }
    foreach (['この記事で紹介しているエリア','おすすめトランクルーム','まとめ'] as $heading) {
        if (!str_contains($body, $heading)) conoha_fail('area_template_structure');
    }
    if (!str_contains($body, 'topread.png') || !preg_match('~(?:px\.a8\.net|moshimo\.com)~', $body)
        || str_contains($body, 'asset://') || str_contains($body, 'image-slot:'))
        conoha_fail('area_template_structure');
    $featured = (int)get_post_thumbnail_id($post->ID);
    if (!$featured || !is_file((string)get_attached_file($featured))) conoha_fail('area_template_featured');
    $tags = new WP_HTML_Tag_Processor($body);
    $images = [];
    while ($tags->next_tag('IMG')) {
        $url = (string)$tags->get_attribute('src');
        if (wp_parse_url($url, PHP_URL_HOST) !== 'trunkroom-navi.click'
            || !preg_match('~/(?:conoha-|mng-editorial-)[a-f0-9]{64}[^/]*\.webp$~iD', $url)) continue;
        $id = (int)attachment_url_to_postid($url);
        if ($id && $id !== $featured && is_file((string)get_attached_file($id))) $images[$id] = true;
    }
    if (count($images) < 4) conoha_fail('area_template_required_images');
}
function conoha_area_category($post, $apply) {
    if (!conoha_area_post($post->post_title) || $post->post_type !== 'post')
        conoha_fail('area_post_required');
    if (!current_user_can('edit_post', $post->ID)) conoha_fail('area_category_permission');
    $term = get_term_by('slug', 'area', 'category');
    if (!$term || is_wp_error($term)) conoha_fail('area_category_missing');
    $wanted = (int) $term->term_id;
    $default = (int) get_option('default_category');
    $before = wp_get_post_categories($post->ID);
    if (is_wp_error($before)) conoha_fail('area_category_read_failed');
    $target = array_values(array_unique(array_merge(array_filter(array_map('intval', $before),
        function ($id) use ($default, $wanted) { return $id !== $default || $id === $wanted; }), [$wanted])));
    sort($target);
    if ($apply) {
        require_once ABSPATH . 'wp-admin/includes/post.php';
        if (wp_check_post_lock($post->ID)) conoha_fail('wordpress_editor_lock');
        $result = wp_set_post_categories($post->ID, $target, false);
        if (is_wp_error($result)) conoha_fail('area_category_assignment_failed');
    }
    $after = array_map('intval', wp_get_post_categories($post->ID));
    sort($after);
    if ($after !== $target || !in_array($wanted, $after, true)) conoha_fail('area_category_unverified');
}
function conoha_snapshot($post) {
    return hash('sha256', serialize([
        $post->post_title, $post->post_name, $post->post_content, (int) get_post_thumbnail_id($post->ID)
    ]));
}
if (in_array($mode, ['publish', 'verify_release', 'set_area_category'], true)) {
    if (!current_user_can('publish_posts')) conoha_fail('publish_permission');
    $post = get_post((int) $input['id']);
    if (!$post || $post->post_type !== 'post' || !in_array($post->post_status, ['draft', 'publish'], true)
        || get_post_meta($post->ID, '_conoha_package_sha', true) !== $input['sha']
        || !hash_equals($input['snapshot'], conoha_snapshot($post))) {
        conoha_fail('draft_changed');
    }
    if (isset($input['expected_slug']) && $post->post_name !== $input['expected_slug']) {
        conoha_fail('post_slug_mismatch');
    }
    if ($mode === 'set_area_category') {
        if ($post->post_status !== 'publish' || !isset($input['expected_slug'])) conoha_fail('publication_state_changed');
        conoha_area_category($post, true);
        conoha_reply(['id' => $post->ID, 'snapshot' => $input['snapshot'], 'status' => 'publish', 'url' => get_permalink($post->ID), 'category' => 'area']);
        return;
    }
    // New regional packages are assigned at intake. Refuse publication if the
    // verified regional category is absent (including after a manual edit).
    if (conoha_area_post($post->post_title)) conoha_area_category($post, $mode === 'publish');
    conoha_news_category($post);
    if ($mode === 'verify_release' && $post->post_status !== 'publish') conoha_fail('publication_state_changed');
    if ($post->post_status === 'draft') {
        conoha_require_area_template($post);
        require_once ABSPATH . 'wp-admin/includes/post.php';
        if (wp_check_post_lock($post->ID)) conoha_fail('wordpress_editor_lock');
        $id = wp_update_post(['ID' => $post->ID, 'post_status' => 'publish'], true);
        if (is_wp_error($id)) conoha_fail('publish_failed');
    }
    $saved = get_post($post->ID);
    if (!$saved || $saved->post_status !== 'publish' || !hash_equals($input['snapshot'], conoha_snapshot($saved))) conoha_fail('publish_unverified');
    conoha_reply(['id' => $post->ID, 'snapshot' => $input['snapshot'], 'status' => 'publish', 'url' => get_permalink($post->ID)]);
    return;
}
if ($mode !== 'draft') conoha_fail('unknown_job');
$dir = $input['directory'];
$manifest = json_decode(file_get_contents($dir . '/article.json'), true, 32, JSON_THROW_ON_ERROR);
$body = file_get_contents($dir . '/article.html');
global $wpdb;
$slug = $manifest['slug'];
$ids = $wpdb->get_col($wpdb->prepare(
    "SELECT ID FROM {$wpdb->posts} WHERE post_name IN (%s, %s)
     AND post_type IN ('post', 'page') LIMIT 2", $slug, $slug . '__trashed'
));
if ($wpdb->last_error || count($ids) > 1) conoha_fail('slug_lookup_failed');
$existing = count($ids) === 1 ? get_post((int) $ids[0]) : null;
if ($existing && ($existing->post_type !== 'post' || $existing->post_status !== 'draft'
    || get_post_meta($existing->ID, '_conoha_package_sha', true) !== $input['sha'])) {
    conoha_fail('slug_conflict');
}
require_once ABSPATH . 'wp-admin/includes/media.php';
require_once ABSPATH . 'wp-admin/includes/file.php';
require_once ABSPATH . 'wp-admin/includes/image.php';
$media = [];
foreach ($manifest['assets'] as $asset) {
    $file = $asset['filename'];
    $id = 0;
    $media_slug = 'conoha-' . $asset['sha256'];
    $matches = $wpdb->get_col($wpdb->prepare(
        "SELECT ID FROM {$wpdb->posts} WHERE post_type = 'attachment' AND post_name = %s LIMIT 2", $media_slug
    ));
    if ($wpdb->last_error || count($matches) > 1) conoha_fail('media_lookup_failed');
    if ($matches) {
        $id = (int) $matches[0];
        $path = get_attached_file($id);
        if (!$path || !is_file($path) || hash_file('sha256', $path) !== $asset['sha256']) {
            conoha_fail('media_conflict');
        }
    } elseif ($existing) {
        conoha_fail('existing_draft_media_missing');
    } else {
        $tmp = wp_tempnam($file);
        if (!$tmp || !copy($dir . '/' . $file, $tmp)) conoha_fail('media_copy_failed');
        try {
            $id = media_handle_sideload(['name' => $media_slug . '.webp', 'tmp_name' => $tmp], 0,
                null, ['post_name' => $media_slug]);
        } finally {
            if (file_exists($tmp)) unlink($tmp);
        }
        if (is_wp_error($id)) conoha_fail('media_import_failed');
    }
    $url = wp_get_attachment_url($id);
    if (!$url || wp_parse_url($url, PHP_URL_HOST) !== $input['domain']) conoha_fail('invalid_media_url');
    $media[$file] = ['id' => $id, 'url' => esc_url_raw($url)];
}
$body = preg_replace_callback('~asset://([a-zA-Z0-9_-]+\.webp)~', function ($match) use ($media) {
    if (!isset($media[$match[1]])) conoha_fail('missing_media_reference');
    return $media[$match[1]]['url'];
}, $body);
$thumbnail = isset($manifest['featured_image']) ? $media[$manifest['featured_image']]['id'] : 0;
$id = $existing ? $existing->ID : wp_insert_post(wp_slash([
    'post_type' => 'post', 'post_status' => 'draft', 'post_title' => $manifest['title'],
    'post_name' => $slug, 'post_content' => $body, 'post_author' => get_current_user_id(),
    'meta_input' => array_filter(['_conoha_package_sha' => $input['sha'], '_thumbnail_id' => $thumbnail]),
]), true);
if (is_wp_error($id) || !$id) conoha_fail('draft_save_failed');
$post = get_post($id);
if (!$post || $post->post_status !== 'draft' || $post->post_name !== $slug
    || $post->post_title !== $manifest['title'] || $post->post_content !== $body
    || get_post_meta($id, '_conoha_package_sha', true) !== $input['sha']
    || (int) get_post_thumbnail_id($id) !== $thumbnail) {
    conoha_fail('draft_readback_mismatch');
}
conoha_news_category($post);
if (conoha_area_post($post->post_title)) conoha_area_category($post, true);
conoha_reply(['id' => $id, 'snapshot' => conoha_snapshot($post), 'status' => 'draft']);

