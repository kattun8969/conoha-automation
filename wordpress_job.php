<?php
// Executed by WP-CLI against the locally configured site.
$mode = $args[0] ?? '';
if (!in_array($mode, ['check', 'verify_release'], true)) {
    WP_CLI::error('governance_migration_hold');
    return;
}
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
if ($mode === 'verify_release') {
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
    if ($post->post_status !== 'publish') {
        conoha_fail('publication_state_changed');
        return;
    }
    $saved = get_post($post->ID);
    if (!$saved || $saved->post_status !== 'publish' || !hash_equals($input['snapshot'], conoha_snapshot($saved))) conoha_fail('publish_unverified');
    conoha_reply(['id' => $post->ID, 'snapshot' => $input['snapshot'], 'status' => 'publish', 'url' => get_permalink($post->ID)]);
    return;
}
conoha_fail('governance_migration_hold');
