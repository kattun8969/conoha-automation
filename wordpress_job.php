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

 // Read-only Pochipp diagnostics; deliberately never return metadata values, API credentials or URLs.
 if ($mode === 'pochipp_probe') {
    if ($input['domain'] !== 'mynewgear.cyou' || wp_parse_url(home_url(), PHP_URL_HOST) !== 'mynewgear.cyou'
        || !current_user_can('publish_posts') || !post_type_exists('pochipps') || !shortcode_exists('pochipp'))
        conoha_fail('pochipp_probe_unavailable');
    $type = get_post_type_object('pochipps');
    $ids = get_posts(['post_type'=>'pochipps','post_status'=>array_values(get_post_stati()),
        'fields'=>'ids','numberposts'=>101,'orderby'=>'ID','order'=>'ASC','suppress_filters'=>true]);
    if (count($ids)>100) conoha_fail('pochipp_probe_limit');
    $posts = []; $schema = []; $sample = 0;
    foreach ($ids as $id) {
        $post = get_post($id);
        if (!current_user_can('edit_post',$id)) conoha_fail('pochipp_probe_permission');
        $posts[] = ['id'=>(int)$id,'slug'=>$post->post_name,'status'=>$post->post_status];
        if ($post->post_status !== 'publish' || $sample++ >= 2) continue;
        foreach (get_post_meta($id) as $key => $values) {
            if (!preg_match('/^_?pochipp[a-zA-Z0-9_-]*$/D',$key)) continue;
            $raw = get_post_meta($id,$key,true);
            $value = is_string($raw) ? json_decode($raw,true) : $raw;
            $fields = is_array($value) ? array_filter(array_keys($value),function($k){
                return is_string($k) && preg_match('/^[a-zA-Z_][a-zA-Z0-9_-]{0,70}$/D',$k);
            }) : [];
            $schema[$key] = ['storage'=>is_string($raw)&&is_array($value)?'json':gettype($raw),
                'fields'=>array_values($fields)];
        }
    }
    $routes = [];
    foreach (rest_get_server()->get_routes() as $route=>$handlers) {
        if (!preg_match('~^/pochipp(?:/|[-_])~i',$route)) continue;
        foreach ($handlers as $h) {
            if (empty($h['methods'])) continue;
            $routes[] = ['route'=>$route,'methods'=>array_keys($h['methods']),
                'args'=>array_keys($h['args']??[])];
        }
    }
    $ajax=[]; global $wp_filter;
    foreach (array_keys($wp_filter) as $hook)
        if (preg_match('/^wp_ajax_[a-zA-Z0-9_-]*pochipp[a-zA-Z0-9_-]*$/iD',$hook)) $ajax[]=$hook;
    conoha_reply(['id'=>0,'status'=>'verified','image_count'=>0,'probe'=>[
        'count'=>count($posts),'posts'=>$posts,'meta_schema'=>$schema,
        'rest_routes'=>array_slice($routes,0,40),'ajax_hooks'=>array_slice($ajax,0,40),
        'rest_base'=>$type->rest_base,'show_in_rest'=>(bool)$type->show_in_rest]]);
    return;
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
// Read-only inspection of a specifically selected legacy article. Never publish here.
if ($mode === 'draft_audit') {
    if ($input['domain'] !== 'trunkroom-navi.click') conoha_fail('audit_site');
    $post = get_post((int) $input['id']);
    if (!$post || $post->post_type !== 'post' || !current_user_can('edit_post', $post->ID))
        conoha_fail('audit_post_missing');
    $featured = (int) get_post_thumbnail_id($post->ID);
    $tags = new WP_HTML_Tag_Processor($post->post_content);
    $images = [];
    $count = 0;
    while ($tags->next_tag('IMG')) {
        ++$count;
        if ($count <= 60) {
            $src = (string) $tags->get_attribute('src');
            $id = (int) attachment_url_to_postid($src);
            $images[] = ['src' => substr($src, 0, 500), 'alt' => substr((string) $tags->get_attribute('alt'), 0, 500),
                'local_attachment' => $id, 'file_exists' => $id > 0 && is_file((string)get_attached_file($id))];
        }
    }
    conoha_reply(['id' => $post->ID, 'status' => $post->post_status, 'slug' => $post->post_name,
        'title' => $post->post_title, 'featured_id' => $featured,
        'featured_url' => $featured ? wp_get_attachment_url($featured) : '',
        'featured_exists' => $featured > 0 && is_file((string)get_attached_file($featured)),
        'image_count' => $count, 'images' => $images,
        'unresolved_assets' => substr_count($post->post_content, 'asset://'),
        'unresolved_image_markers' => substr_count($post->post_content, 'conoha-image:')]);
    return;
}
// Read-only re-approval of a WordPress draft matching a verified editorial journal.
// Only the private dispatcher may request this for the original package and exact content.
if ($mode === 'reviewed_snapshot') {
    if ($input['domain'] !== 'trunkroom-navi.click' || !current_user_can('publish_posts'))
        conoha_fail('reviewed_publish_permission');
    $post = get_post((int) $input['id']);
    $reviewed = $input['reviewed'] ?? [];
    if (!$post || $post->post_type !== 'post' || !in_array($post->post_status, ['draft','publish'], true)
        || !current_user_can('edit_post', $post->ID)
        || !conoha_area_post($post->post_title)
        || get_post_meta($post->ID, '_conoha_package_sha', true) !== $input['sha']
        || $post->post_name !== $input['expected_slug']
        || $post->post_name !== ($reviewed['post_name'] ?? null)
        || $post->post_title !== ($reviewed['post_title'] ?? null)
        || $post->post_content !== ($reviewed['post_content'] ?? null)
        || (int) get_post_thumbnail_id($post->ID) !== ($reviewed['featured'] ?? null)
        || (int) get_post_thumbnail_id($post->ID) < 1
        || !is_file((string) get_attached_file(get_post_thumbnail_id($post->ID)))
        || str_contains($post->post_content, 'asset://')) {
        conoha_fail('reviewed_draft_changed');
    }
    conoha_reply(['id' => $post->ID, 'snapshot' => conoha_snapshot($post), 'status' => $post->post_status]);
    return;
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

