<?php
// Run via WP-CLI eval-file on kajiplus.info only.
// Arguments: front-page ID, exact existing news block SHA256, path to existing news block.
// The old block must be a unique exact substring; no guessed section boundaries.
if (!defined('WP_CLI') || !WP_CLI || wp_parse_url(home_url(), PHP_URL_HOST) !== 'kajiplus.info') { throw new RuntimeException('site_mismatch'); }
if (!current_user_can('manage_options')) { WP_CLI::error('permission_required'); }
$id = (int) ($args[0] ?? 0);
$expected = $args[1] ?? '';
$file = $args[2] ?? '';
$p = get_post($id);
if (!$p || $p->post_type !== 'page' || $p->post_status !== 'publish' || (int)get_option('page_on_front') !== $id) WP_CLI::error('front_page_mismatch');
$old = is_file($file) ? file_get_contents($file) : '';
if (!$old || !hash_equals(hash('sha256', $old), $expected) || substr_count($p->post_content, $old) !== 1) WP_CLI::error('news_section_mismatch');
$term = get_term_by('slug', 'industry-news', 'category');
if (!$term) { $result = wp_insert_term('業界ニュース', 'category', ['slug'=>'industry-news']); if (is_wp_error($result)) WP_CLI::error($result->get_error_message()); $term = get_term($result['term_id'], 'category'); }
$news = get_post(481);
if (!$news || $news->post_type !== 'post' || $news->post_name !== 'slot-news-20261208') WP_CLI::error('news_post_mismatch');
$result = wp_set_post_categories(481, [(int)$term->term_id], true);
if (is_wp_error($result)) WP_CLI::error($result->get_error_message());
$attrs = wp_json_encode(['postsToShow'=>5,'displayPostDate'=>true,'order'=>'desc','orderBy'=>'date','categories'=>[['id'=>(int)$term->term_id]]], JSON_UNESCAPED_SLASHES);
$block = '<!-- wp:heading --><h2 class="wp-block-heading">業界ニュース</h2><!-- /wp:heading -->' . "\n" . '<!-- wp:latest-posts '.$attrs.' /-->' . "\n" . '<!-- wp:paragraph --><p><a href="'.esc_url(get_category_link($term->term_id)).'">ニュース一覧を見る</a></p><!-- /wp:paragraph -->';
$before = $p->post_content;
$after = str_replace($old, $block, $before);
if (get_post($id)->post_content !== $before) WP_CLI::error('concurrent_edit');
$saved = wp_update_post(wp_slash(['ID'=>$id,'post_content'=>$after]), true);
if (is_wp_error($saved) || get_post($id)->post_content !== $after) WP_CLI::error('save_failed');
$response = wp_safe_remote_get(add_query_arg('news_verify', time(), home_url('/')), ['timeout'=>20,'redirection'=>0]);
if (is_wp_error($response) || wp_remote_retrieve_response_code($response)!==200 || !str_contains(wp_remote_retrieve_body($response), get_permalink(481))) {
 if (get_post($id)->post_content === $after) wp_update_post(wp_slash(['ID'=>$id,'post_content'=>$before]));
 WP_CLI::error('public_verification_failed');
}
WP_CLI::success('news_list_verified');
