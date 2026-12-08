<?php
/**
 * Plugin Name: Minna News Category
 * Description: Classify dated news intake posts for the dynamic front-page list.
 */
if (!defined('ABSPATH')) exit;
add_action('wp_after_insert_post', static function ($id, $post) {
    if (wp_parse_url(home_url(), PHP_URL_HOST) !== 'kajiplus.info'
        || $post->post_type !== 'post'
        || !in_array($post->post_status, ['draft','publish','future'], true)
        || !preg_match('/^slot-news-[0-9]{8}(?:-[a-z0-9-]+)?$/D', $post->post_name)) return;
    $term = get_term_by('slug', 'industry-news', 'category');
    if (!$term) {
        $created = wp_insert_term('業界ニュース', 'category', ['slug'=>'industry-news']);
        $term = is_wp_error($created) ? get_term_by('slug','industry-news','category') : get_term($created['term_id'],'category');
    }
    if (!$term || is_wp_error($term)) { error_log('minna_news_category_missing'); return; }
    if (has_category((int)$term->term_id, $id)) return;
    $result = wp_set_post_categories($id, [(int)$term->term_id], true);
    if (is_wp_error($result)) error_log('minna_news_category_assignment_failed');
}, 20, 2);
