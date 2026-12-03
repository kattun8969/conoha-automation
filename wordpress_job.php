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
function conoha_snapshot($post) {
    return hash('sha256', serialize([
        $post->post_title, $post->post_name, $post->post_content, (int) get_post_thumbnail_id($post->ID)
    ]));
}
if ($mode === 'audit') {
    $id = $input['id'] ?? 0;
    if (!is_int($id) || $id < 1) conoha_fail('invalid_audit_id');
    $post = get_post($id);
    if (!$post || $post->post_type !== 'post' ||
        !in_array($post->post_status, ['draft', 'publish'], true) ||
        !current_user_can('edit_post', $id)) conoha_fail('audit_post_unavailable');
    $thumbnail = (int) get_post_thumbnail_id($id);
    $images = 0;
    $missing_alt = 0;
    $local_missing = 0;
    $external = 0;
    $unresolved = substr_count($post->post_content, 'asset://');
    $parser = new WP_HTML_Tag_Processor($post->post_content);
    while ($parser->next_tag('IMG')) {
        $images++;
        $src = $parser->get_attribute('src');
        $alt = $parser->get_attribute('alt');
        if (!is_string($alt) || trim($alt) === '') $missing_alt++;
        if (!is_string($src) || $src === '') {
            $local_missing++;
            continue;
        }
        if (wp_parse_url($src, PHP_URL_HOST) !== $input['domain']) {
            $external++;
            continue;
        }
        $attachment = attachment_url_to_postid($src);
        $file = $attachment ? get_attached_file($attachment) : false;
        if (!$file || !is_file($file) || !is_readable($file)) $local_missing++;
    }
    $file = $thumbnail ? get_attached_file($thumbnail) : false;
    $thumbnail_ok = $file && is_file($file) && is_readable($file);
    conoha_reply([
        'id' => $id, 'status' => $post->post_status,
        'snapshot' => conoha_snapshot($post),
        'image_count' => $images, 'missing_alt' => $missing_alt,
        'local_image_unverified' => $local_missing, 'external_images' => $external,
        'unresolved_assets' => $unresolved, 'thumbnail_file_ok' => (bool) $thumbnail_ok
    ]);
    return;
}
if ($mode === 'publish') {
    if (!current_user_can('publish_posts')) conoha_fail('publish_permission');
    $post = get_post((int) $input['id']);
    if (!$post || $post->post_type !== 'post' || !in_array($post->post_status, ['draft', 'publish'], true)
        || get_post_meta($post->ID, '_conoha_package_sha', true) !== $input['sha']
        || !hash_equals($input['snapshot'], conoha_snapshot($post))) {
        conoha_fail('draft_changed');
    }
    if ($post->post_status === 'draft') {
        $id = wp_update_post(['ID' => $post->ID, 'post_status' => 'publish'], true);
        if (is_wp_error($id)) conoha_fail('publish_failed');
    }
    if (get_post_status($post->ID) !== 'publish') conoha_fail('publish_unverified');
    conoha_reply(['id' => $post->ID, 'snapshot' => $input['snapshot'], 'status' => 'publish']);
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
conoha_reply(['id' => $id, 'snapshot' => conoha_snapshot($post), 'status' => 'draft']);
