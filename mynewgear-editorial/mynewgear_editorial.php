<?php
// WP-CLI only. Load the normal site plugins so Pochipp uses the site's own settings.
// BEGIN MINNA NEWS TOP HELPER
// Pure scoped transformation of the legacy Minna homepage news panel.
function minna_news_section($html) {
    // Find the one authored panel and count nested sections until its matching close.
    preg_match_all('~</?section\b[^>]*>~i', $html, $tags, PREG_OFFSET_CAPTURE);
    $starts = [];
    foreach ($tags[0] as $i => [$tag, $offset]) {
        if (preg_match('~^<section\b[^>]*\sid=["\']mh-news["\']~i', $tag)) $starts[] = $i;
    }
    if (count($starts) !== 1) throw new RuntimeException('minna_news_panel_missing_or_ambiguous');
    $start = $tags[0][$starts[0]][1];
    $depth = 0;
    for ($i = $starts[0]; $i < count($tags[0]); $i++) {
        [$tag, $offset] = $tags[0][$i];
        $depth += str_starts_with($tag, '</') ? -1 : 1;
        if ($depth === 0) return [substr($html, $start, $offset + strlen($tag) - $start), $start];
    }
    throw new RuntimeException('minna_news_panel_unbalanced');
}

function minna_news_piece($html, $attrs, $archive_url) {
    [$section, $offset] = minna_news_section($html);
    if (preg_match('~\sid=["\']industry-news["\']~i', $html)
        || preg_match_all('~<h2\b[^>]*\sid=["\']minna-top-news["\'][^>]*>~i', $section) !== 1
        || preg_match('~<!--\s*/?wp:~i', $section)) {
        throw new RuntimeException('minna_news_panel_structure');
    }
    $anchor = '~<div\b(?=[^>]*\sid=["\']minna-news-list["\'])[^>]*>~i';
    if (preg_match_all($anchor, $section, $found, PREG_OFFSET_CAPTURE) !== 1) {
        throw new RuntimeException('minna_legacy_news_list_missing');
    }
    $pos = $found[0][0][1];
    $prefix = substr($html, 0, $offset);
    // The legacy panel may be part of one large Custom HTML block. Split only
    // that surrounding block; leave freeform HTML alone.
    $depth = substr_count($prefix, '<!-- wp:html -->') - substr_count($prefix, '<!-- /wp:html -->');
    if ($depth < 0 || $depth > 1) throw new RuntimeException('minna_news_html_block_boundary');
    $before = substr($section, 0, $pos);
    $legacy = substr($section, $pos);
    $close = strripos($legacy, '</section');
    if ($close === false) throw new RuntimeException('minna_news_panel_structure');
    $dynamic = '<div id="industry-news">' . ($depth ? '<!-- /wp:html -->' : '')
        . "\n<!-- wp:latest-posts " . $attrs . " /-->\n"
        . ($depth ? '<!-- wp:html -->' : '')
        . '<p><a href="' . $archive_url . '">ニュース一覧を見る</a></p></div>'
        . '<details class="minna-news-archive"><summary>過去のニュース</summary>';
    return $before . $dynamic . substr($legacy, 0, $close) . '</details>' . substr($legacy, $close);
}
// END MINNA NEWS TOP HELPER

// Narrow, approved migration of the legacy Minna "new machines" panel.
// No general #id adoption, no rendered HTML used as raw, no full-page replacement.
function minna_new_panel_pattern() {
    return '~<section\s+class="mh-panel mh-catalog"\s+id="mh-new"\s*>(?:(?!</?section\b).)*?</section>~s';
}
function minna_new_panel_get($html) {
    mng_require(preg_match_all('~\bid\s*=\s*["\']mh-new["\']~i', $html) === 1
        && preg_match_all(minna_new_panel_pattern(), $html, $found) === 1, 'minna_new_panel_missing_or_ambiguous');
    mng_require(!preg_match('~<!--\s*/?wp:~i', $found[0][0]), 'minna_new_panel_block_boundary');
    return $found[0][0];
}
function minna_new_panel_cards() {
    return [
        '/majo-to-yajuu/' => '<article class="mh-card" data-search="スマスロ 魔女と野獣 まじょとやじゅう"><a class="mh-card-main" href="/majo-to-yajuu/"><span class="mh-cover" aria-hidden="true">魔女と野獣</span><strong>魔女と野獣</strong></a><small>2026年12月21日導入</small></article>',
        '/blue-reflection/' => '<article class="mh-card" data-search="Lブルーリフレクション帝 ブルーリフレクション ブルリフ"><a class="mh-card-main" href="/blue-reflection/"><span class="mh-cover" aria-hidden="true">ブルーリフレクション帝</span><strong>ブルーリフレクション帝</strong></a><small>2026年12月21日導入</small></article>'
    ];
}
function minna_new_panel_legacy_paths() {
    return ['/slot-machines/bancho-banzuke/','/slot-machines/twinangel2/','/slot-machines/assault-lily/',
        '/slot-machines/zegapain-etr/','/slot-machines/basilisk-4/'];
}
function minna_new_panel_plan($html) {
    $panel = minna_new_panel_get($html);
    mng_require(substr_count($panel, '<article class="mh-card"') === 5
        && substr_count($panel, '<div class="mh-grid">') === 1, 'minna_new_panel_card_structure');
    foreach (minna_new_panel_legacy_paths() as $path) {
        mng_require(substr_count($panel, 'href="' . $path . '"') === 1, 'minna_new_panel_expected_card_missing');
    }
    foreach (minna_new_panel_cards() as $path => $card) {
        mng_require(!str_contains($panel, 'href="' . $path . '"'), 'minna_new_panel_target_already_present');
    }
    $patch = str_replace('<small>導入予定 12月7日</small>', '<small>2026年12月7日導入</small>', $panel, $early);
    $patch = str_replace('<small>導入予定 12月21日</small>', '<small>2026年12月21日導入</small>', $patch, $late);
    mng_require($early === 4 && $late === 1, 'minna_new_panel_date_conflict');
    $patch = preg_replace_callback('~</div>\s*</section>$~s', static fn($m) =>
        implode('', minna_new_panel_cards()) . $m[0], $patch, 1, $count);
    mng_require($count === 1 && minna_new_panel_verified($patch), 'minna_new_panel_patch_conflict');
    // Only the exact approved interim rule may be removed. Keep other Muse styles and panels.
    $rule = '#mh-new .mh-card small{display:none!important}';
    mng_require(substr_count($html, $rule) <= 1, 'minna_new_panel_hide_rule_conflict');
    $clean = str_replace($rule, '', $html);
    $clean = str_replace('/* interim 2026-12-24: mh-new formal update pending (issue #12); hide stale date labels only, keep cards/nav/search */', '', $clean);
    return [$clean, $patch];
}
function minna_new_panel_verified($html) {
    try {
        $panel = minna_new_panel_get($html);
    } catch (Throwable $error) {
        return false;
    }
    if (substr_count($panel, '<article class="mh-card"') !== 7
        || substr_count($panel, '<small>2026年12月7日導入</small>') !== 4
        || substr_count($panel, '<small>2026年12月21日導入</small>') !== 3
        || str_contains($panel, '導入予定')
        || str_contains($html, '#mh-new .mh-card small{display:none!important}')) return false;
    foreach (array_merge(minna_new_panel_legacy_paths(), array_keys(minna_new_panel_cards())) as $path) {
        if (substr_count($panel, 'href="' . $path . '"') !== 1) return false;
    }
    return true;
}

const MNG_DOMAINS = ['mynewgear' => 'mynewgear.cyou', 'trunkroom' => 'trunkroom-navi.click', 'minna' => 'kajiplus.info'];

function mng_domain() {
    return MNG_DOMAINS[$GLOBALS['mng_request']['site'] ?? 'mynewgear'] ?? '';
}
const MNG_FIELDS = ['post_title', 'post_name', 'post_content', 'post_status'];

function mng_require($condition, $reason) {
    if (!$condition) throw new RuntimeException($reason);
}

function mng_json($path) {
    return json_decode(file_get_contents($path), true, 32, JSON_THROW_ON_ERROR);
}

function mng_save($path, $data) {
    $temporary = tempnam(dirname($path), '.editorial-');
    mng_require($temporary !== false, 'journal_create_failed');
    try {
        $encoded = wp_json_encode($data, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
        mng_require($encoded && file_put_contents($temporary, $encoded, LOCK_EX) === strlen($encoded)
            && rename($temporary, $path), 'journal_write_failed');
    } finally {
        if (is_file($temporary)) unlink($temporary);
    }
}

function mng_snapshot($id) {
    clean_post_cache($id);
    $post = get_post($id);
    $top = ($GLOBALS['mng_request']['job']['action'] ?? '') === 'rewrite_top';
    $kind = $GLOBALS['mng_request']['job']['post_type'] ?? ($top ? 'page' : 'post');
    mng_require(in_array($kind, ['post','page','minna_machine'], true), 'unsupported_post_type');
    mng_require($kind !== 'minna_machine' || mng_domain() === 'kajiplus.info', 'site_post_type_mismatch');
    mng_require($post && $post->post_type === $kind, 'post_missing');
    if ($kind === 'page' && !$top) mng_require((int)get_option('page_on_front') !== $id, 'front_page_requires_rewrite_top');
    if ($top) {
        mng_require(get_option('show_on_front') === 'page' && (int) get_option('page_on_front') === $id,
            'front_page_target_mismatch');
    }
    return array_intersect_key($post->to_array(), array_flip(MNG_FIELDS)) + [
        'featured' => (int) get_post_thumbnail_id($id),
        'url' => $post->post_status === 'publish' ? get_permalink($id) : '',
    ];
}

function mng_find($job, $sha) {
    global $wpdb;
    $slug = $job['slug'];
    if (mng_domain() === 'kajiplus.info' && $job['action'] === 'rewrite_top' && ($job['post_id'] ?? 0) === 12 && $slug === 'minna-home') {
        $slug = '%e3%81%bf%e3%82%93%e3%81%aa%e3%81%ae%e6%9c%9f%e5%be%85%e5%80%a4';
    }
    $ids = array_map('intval', $wpdb->get_col($wpdb->prepare(
        "SELECT ID FROM {$wpdb->posts}
         WHERE post_type = %s AND post_name IN (%s,%s) LIMIT 3",
        $job['post_type'] ?? ($job['action'] === 'rewrite_top' ? 'page' : 'post'), $slug, $slug . '__trashed'
    )));
    mng_require(!$wpdb->last_error && count($ids) <= 1, 'slug_conflict');
    $id = $job['post_id'] ?? ($ids[0] ?? 0);
    if (!$id) return 0;
    $snapshot = mng_snapshot($id);
    mng_require($snapshot['post_name'] === $slug && (!$ids || $ids === [$id]), 'post_slug_mismatch');
    if ($job['action'] === 'create') {
        mng_require(get_post_meta($id, '_mng_editorial_create', true) === $sha
            && $snapshot['post_status'] === 'draft', 'slug_conflict');
    } else {
        $expected = in_array($job['action'], ['publish_draft', 'edit_draft'], true) ? 'draft' : 'publish';
        mng_require($snapshot['post_status'] === $expected, 'post_status_mismatch');
    }
    return $id;
}

function mng_refs($html) {
    // Read attributes through the same HTML tokenizer for source and public HTML.
    $tags = new WP_HTML_Tag_Processor($html);
    $refs = ['links' => [], 'images' => [], 'embeds' => [], 'ids' => []];
    while ($tags->next_tag()) {
        $tag = $tags->get_tag();
        $id = $tags->get_attribute('id');
        if (is_string($id)) $refs['ids'][] = $id;
        $class = $tags->get_attribute('class');
        if (is_string($class) && preg_match('~(?:^|\s)(adsbygoogle|code-block|ad-inserter|pochipp-box|yyi-rinker-contents)(?:\s|$)~i', $class, $ad)) {
            $refs['embeds'][] = strtolower($ad[1]);
        }
        foreach ($tag === 'A' ? ['href'] : ($tag === 'IMG' ? ['src', 'data-src', 'data-lazy-src'] : ['src']) as $attr) {
            $value = $tags->get_attribute($attr);
            if (!is_string($value) || $value === '') continue;
            if ($tag === 'A') $refs['links'][] = $value;
            if ($tag === 'IMG' && !str_starts_with($value, 'data:')) $refs['images'][] = $value;
            if (in_array($tag, ['IFRAME', 'SCRIPT', 'VIDEO', 'EMBED'], true)) $refs['embeds'][] = $value;
        }
    }
    preg_match_all('~\[(?:pochipp(?:_link)?|rakuten|amazon|rinker|kaereba|adinserter|ad_insert)[\s\]][^\r\n<\]]*\]?|<!--\s*wp:(?:pochipp/|block\s|[^\s]+/(?:ad|advertisement)\b)[^>]*-->~i',
        $html, $shortcodes);
    $refs['embeds'] = array_merge($refs['embeds'], $shortcodes[0]);
    return array_map(static function ($values) { return array_values(array_unique($values)); }, $refs);
}

function mng_https($url) {
    $parts = wp_parse_url($url);
    return $parts && ($parts['scheme'] ?? '') === 'https' && !empty($parts['host'])
        && empty($parts['user']) && empty($parts['pass']) && empty($parts['port']);
}

function mng_affiliate_provider($url) {
    if (!mng_https($url)) return null;
    $parts = wp_parse_url($url);
    $host = strtolower($parts['host']);
    $path = $parts['path'] ?? '';
    parse_str($parts['query'] ?? '', $params);
    if ($host === 'af.moshimo.com' && str_starts_with($path, '/af/c/click')
        && !empty($params['a_id']) && !empty($params['p_id']) && !empty($params['pc_id'])) return 'moshimo';
    if ($host === 'ck.jp.ap.valuecommerce.com' && $path === '/servlet/referral'
        && !empty($params['sid']) && !empty($params['pid'])) return 'valuecommerce';
    if (in_array($host, ['amazon.co.jp', 'www.amazon.co.jp'], true) && !empty($params['tag'])) return 'amazon';
    if ($host === 'hb.afl.rakuten.co.jp' && preg_match('~^/(?:hgc|ichiba)/[a-z\d.-]+~i', $path)) return 'rakuten';
    if ($host === 'h.accesstrade.net' && $path === '/sp/cc' && !empty($params['rk']) && !empty($params['url'])) return 'accesstrade';
    if ($host === 'px.a8.net' && !empty($params['a8mat'])) return 'a8';
    return null;
}

function mng_cards($job, $master, $outside) {
    $cards = [];
    $products = [];
    foreach ($master['products'] as $product) {
        mng_require(!isset($products[$product['key']]), 'product_master_duplicate');
        $products[$product['key']] = $product;
    }
    $tracking = [];
    $missing = [];
    $product_ids = [];
    $product_images = [];
    foreach ($job['products'] ?? [] as $key) {
        mng_require(isset($products[$key]) && shortcode_exists('pochipp'), 'pochipp_unavailable');
        $product = $products[$key];
        $id = $product['pochipp_id'] ?? null;
        $record = $id ? get_post($id) : null;
        // Accept a missing ID only if an exact, unique match exists in Pochipp.
        if (!$record && !$id && post_type_exists('pochipps')) {
            $matches = get_posts(['post_type' => 'pochipps', 'post_status' => 'publish',
                'title' => $product['name'], 'numberposts' => 2, 'suppress_filters' => true]);
            if (count($matches) === 1) $record = $matches[0];
        }
        mng_require($record && $record->post_type === 'pochipps' && $record->post_status === 'publish'
            && trim($record->post_title) === trim($product['name']), 'pochipp_product_unverified');
        $id = (int) $record->ID;
        $shortcode = '[pochipp id="' . $id . '"]';
        $rendered = do_shortcode($shortcode);
        $refs = mng_refs($rendered);
        mng_require($rendered !== $shortcode && count(array_filter($refs['images'], 'mng_https')) > 0
            && count(array_filter($refs['links'], 'mng_https')) > 0, 'pochipp_card_incomplete');
        $product_ids[$key] = $id;
        $product_images[] = array_values(array_filter($refs['images'], 'mng_https'))[0];
        $known = array_values(array_filter($refs['links'], 'mng_affiliate_provider'));
        if (!$known) $missing[] = $key;
        $tracking = array_merge($tracking, $known);
        if (!preg_match('~\[pochipp\s+id=["\']?' . $id . '(?!\d)|<!--\s*wp:pochipp/linkbox\s+[^>]*"pid"\s*:\s*' . $id . '(?!\d)~', $outside)) {
            $cards[] = '<!-- wp:shortcode -->' . "\n" . $shortcode . "\n<!-- /wp:shortcode -->";
        }
    }
    foreach ($job['direct_links'] ?? [] as $key) {
        mng_require(isset($products[$key]), 'affiliate_product_unknown');
        $entry = $products[$key];
        $added = false;
        // Formal direct URLs can be stored in a private site config. The product master
        // controls which shops are authorized for each product.
        $config = dirname($GLOBALS['mng_request']['journal'], 3) . '/config/editorial-affiliates.json';
        $registry = is_file($config) && (fileperms($config) & 0077) === 0 && !is_link($config) ? mng_json($config) : [];
        foreach ($entry['allowed_shops'] ?? [] as $shop) {
            $item = $registry[$key][$shop] ?? null;
            if (!is_array($item) || empty($item['provider']) || !is_string($item['url'] ?? null)
                || mng_affiliate_provider($item['url']) !== $item['provider']) continue;
            $cards[] = '<p><a rel="sponsored nofollow noopener" href="' . esc_url($item['url'])
                . '">' . esc_html($entry['name'] . 'を' . $shop . 'で見る') . '</a></p>';
            $tracking[] = $item['url'];
            $added = true;
        }
        if (!$added) $missing[] = $key;
    }
    mng_require(empty($job['require_affiliate']) || ($tracking && !$missing), 'confirmed_affiliate_missing');
    return [$cards, $product_ids, array_values(array_unique($tracking)), array_values(array_unique($missing)), $product_images];
}

function mng_media($assets, $apply) {
    global $wpdb;
    $media = [];
    if (!$assets) return $media;
    mng_require(current_user_can('upload_files'), 'wordpress_upload_permission');
    require_once ABSPATH . 'wp-admin/includes/file.php';
    require_once ABSPATH . 'wp-admin/includes/media.php';
    require_once ABSPATH . 'wp-admin/includes/image.php';
    foreach ($assets as $name => $asset) {
        $source = $asset['path'];
        $sha = $asset['sha'];
        $data = wp_check_filetype_and_ext($source, $name);
        mng_require(in_array($data['type'], ['image/webp', 'image/png', 'image/jpeg'], true)
            && hash_file('sha256', $source) === $sha, 'invalid_image_asset');
        $slug = 'mng-editorial-' . $sha;
        $ids = $wpdb->get_col($wpdb->prepare(
            "SELECT ID FROM {$wpdb->posts} WHERE post_type='attachment' AND post_name=%s LIMIT 2", $slug
        ));
        mng_require(!$wpdb->last_error && count($ids) <= 1, 'media_conflict');
        $id = (int) ($ids[0] ?? 0);
        if (!$id && $apply) {
            $temporary = wp_tempnam($name);
            mng_require($temporary && copy($source, $temporary), 'media_stage_failed');
            try {
                $id = media_handle_sideload(['name' => $slug . '.' . $data['ext'], 'tmp_name' => $temporary],
                    0, null, ['post_name' => $slug, 'meta_input' => ['_mng_source_sha' => $sha]]);
                mng_require(!is_wp_error($id) && $id, 'media_import_failed');
            } finally {
                if (is_file($temporary)) unlink($temporary);
            }
        }
        if ($id) {
            $path = get_attached_file($id);
            mng_require($path && is_file($path) && get_post_meta($id, '_mng_source_sha', true) === $sha, 'media_conflict');
        }
        $url = $id ? wp_get_attachment_url($id) : 'https://' . mng_domain() . '/wp-content/uploads/' . $slug . '.' . $data['ext'];
        mng_require(mng_https($url) && wp_parse_url($url, PHP_URL_HOST) === mng_domain(), 'invalid_media_url');
        $media[$name] = ['id' => $id, 'url' => $url];
    }
    return $media;
}

function mng_image_replacements($body, $rules, $media) {
    foreach ($rules as $before => $name) {
        $after = $media[$name]['url'];
        if ($before === $after) continue;
        $tags = new WP_HTML_Tag_Processor($body);
        $count = 0;
        while ($tags->next_tag('IMG')) {
            $matched = false;
            foreach (['src', 'data-src', 'data-lazy-src'] as $attr) {
                if ($tags->get_attribute($attr) === $before) {
                    $tags->set_attribute($attr, $after);
                    $matched = true;
                }
            }
            if ($matched) {
                ++$count;
                // Stored art direction and editor classes must agree with the new image.
                foreach (['srcset', 'sizes', 'data-srcset', 'width', 'height'] as $attr) $tags->remove_attribute($attr);
                $class = (string) $tags->get_attribute('class');
                if (preg_match('~\bwp-image-(\d+)\b~', $class, $old_id) && $media[$name]['id']) {
                    $tags->set_attribute('class', str_replace($old_id[0], 'wp-image-' . $media[$name]['id'], $class));
                    if ($tags->get_attribute('data-id') === $old_id[1]) $tags->set_attribute('data-id', (string) $media[$name]['id']);
                }
            }
        }
        mng_require($count > 0, 'old_body_image_not_found');
        $body = $tags->get_updated_html();
        // Keep the attachment ID in an image-block comment synchronized with its element.
        if ($media[$name]['id']) {
            $body = preg_replace_callback('~<!-- wp:image(\s+\{[^\r\n]*?\})? -->.*?<!-- /wp:image -->~s',
                static function ($match) use ($after, $media, $name) {
                    if (!in_array($after, mng_refs($match[0])['images'], true) || empty($match[1])) return $match[0];
                    $attrs = json_decode(trim($match[1]), true, 32, JSON_THROW_ON_ERROR);
                    if (!isset($attrs['id'])) return $match[0];
                    $attrs['id'] = $media[$name]['id'];
                    return substr_replace($match[0], ' ' . serialize_block_attributes($attrs), strlen('<!-- wp:image'), strlen($match[1]));
                }, $body);
        }
    }
    return $body;
}

function mng_plan($request, $before, $apply) {
    $job = $request['job'];
    $old = $before['post_content'];
    $patch = $request['body'];
    $section = $job['section'] ?? null;
    $news_top = mng_domain() === 'kajiplus.info' && $job['action'] === 'rewrite_top'
        && ($job['post_id'] ?? 0) === 12 && $section === 'industry-news'
        && ($job['approved'] ?? false) === true
        && trim($patch ?? '') === '<section id="industry-news">MINNA_DYNAMIC_NEWS</section>';
    $news_links = [];
    $minna_new = mng_domain() === 'kajiplus.info' && ($job['action'] ?? '') === 'rewrite_top'
        && ($job['post_id'] ?? 0) === 12 && ($job['slug'] ?? '') === 'minna-home' && $section === 'mh-new'
        && ($job['approved'] ?? false) === true
        && trim($patch ?? '') === '<section id="mh-new">MINNA_NEW_CARDS_20261224</section>';
    if ($minna_new) {
        // Verify exact live targets before making a change. Do not change post type or URLs here.
        foreach ([499 => 'majo-to-yajuu', 477 => 'blue-reflection'] as $id => $slug) {
            $post = get_post($id);
            mng_require($post && $post->post_type === 'post' && $post->post_status === 'publish'
                && $post->post_name === $slug && get_permalink($post) === home_url('/' . $slug . '/'),
                'minna_new_panel_target_changed');
        }
        [$old, $patch] = minna_new_panel_plan($old);
    }
    // Site-specific, owner-approved repair: only the actual front page and designated marker.
    if (mng_domain() === 'kajiplus.info' && $job['action'] === 'rewrite_top'
        && ($job['post_id'] ?? 0) === 12 && $section === 'mh-top-repair'
        && ($job['approved'] ?? false) === true
        && trim($patch) === '<section id="mh-top-repair">MINNA_TOP_REPAIR_20261212</section>') {
        $targets = [];
        foreach (['magireco'=>459, 'akamater'=>474, 'blue-reflection'=>477, 'biohazard5'=>0] as $name=>$id) {
            $target = $id ? get_post($id) : get_page_by_path($name, OBJECT, 'post');
            mng_require($target && $target->post_type === 'post' && $target->post_name === $name 
                && $target->post_status === 'publish', 'minna_target_missing');
            $url = get_permalink($target);
            mng_require(mng_https($url) && wp_parse_url($url, PHP_URL_HOST) === mng_domain(), 'minna_target_url');
            $targets[$name] = wp_parse_url($url, PHP_URL_PATH);
        }
        $tags = new WP_HTML_Tag_Processor($old);
        while ($tags->next_tag('A')) {
            $href = $tags->get_attribute('href');
            if (!is_string($href)) continue;
            foreach (['/slot-machines/magireco/', home_url('/slot-machines/magireco/')] as $prefix) {
                if ($href === $prefix || str_starts_with($href, $prefix . '#')) {
                    $tags->set_attribute('href', $targets['magireco'] . substr($href, strlen($prefix)));
                    break;
                }
            }
        }
        $old = $tags->get_updated_html();
        $card = static function($url, $name, $terms, $date = '') {
            return '<article class="mh-card" data-search="' . esc_attr($terms) . '"><a class="mh-card-main" href="' . esc_attr($url)
                . '"><span class="mh-cover" aria-hidden="true">画像準備中</span><strong>' . esc_html($name) . '</strong></a>'
                . ($date ? '<small>' . esc_html($date) . '</small>' : '') . '</article>';
        };
        foreach ([
            'mh-new'=>[
                ['akamater','Lアカマター','アカマター アカマスター','12月7日導入予定'],
                ['blue-reflection','Lブルーリフレクション帝','ブルーリフレクション ブルリフ','12月21日導入予定']
            ],
            'mh-directory'=>[['biohazard5','スマスロ バイオハザード5','バイオ5 バイオハザード5','']]
        ] as $panel=>$entries) {
            $insert = '';
            foreach ($entries as [$name,$title,$terms,$date]) {
                if (!in_array($targets[$name], mng_refs($old)['links'], true)) {
                    $insert .= $card($targets[$name], $title, $terms, $date);
                }
            }
            if ($insert !== '') {
                $pattern = '~(<section\\b[^>]*\\bid=["\']' . preg_quote($panel, '~') . '["\'][^>]*>\\s*<h2\\b[^>]*>.*?</h2>\\s*<div\\b[^>]*\\bclass=["\']mh-grid["\'][^>]*>)~s';
                mng_require(preg_match_all($pattern, $old) === 1, 'minna_catalogue_structure');
                $old = preg_replace_callback($pattern, static fn($m) => $m[1] . $insert, $old, 1);
            }
        }
        $patch = '<section id="mh-top-repair" hidden><style>#mh-new .mh-grid{display:flex;gap:12px;overflow-x:auto;scroll-snap-type:x proximity;padding:0 0 10px;overscroll-behavior-x:contain}#mh-new .mh-card{flex:0 0 clamp(150px,45vw,176px);scroll-snap-align:start}#mh-new .mh-card[hidden]{display:none}.mh-card-main img,.mh-cover{background:#fff!important}</style></section>';
    }
    $begin = $section ? '<!-- mng-editorial:' . $section . ':start -->' : '';
    $end = $section ? '<!-- mng-editorial:' . $section . ':end -->' : '';
    $section_pattern = $section ? '~' . preg_quote($begin, '~') . '.*?' . preg_quote($end, '~') . '~s' : null;
    if ($section) {
        $found = preg_match_all($section_pattern, $old);
        mng_require($found <= 1 && substr_count($old, $begin) === $found && substr_count($old, $end) === $found,
            'section_marker_conflict');
        if (!$found && in_array($section, mng_refs($old)['ids'], true)) {
            // Adopt an existing authored section only when the top-level wrapper is unambiguous.
            $section_pattern = $minna_new ? minna_new_panel_pattern() :
                '~<section\s+id="' . preg_quote($section, '~') . '"\s*>(?:(?!<section\b).)*?</section>~s';
            mng_require(preg_match_all($section_pattern, $old) === 1, 'existing_section_conflict');
        }
    }
    if ($news_top) {
        mng_require(!$found, 'news_already_installed');
        [$news_panel, $news_offset] = minna_news_section($old);
    }
    $outside = $news_top ? substr_replace($old, '', $news_offset, strlen($news_panel))
        : ($section ? preg_replace($section_pattern, '', $old) : ($patch !== null ? '' : $old));
    [$cards, $product_ids, $tracking, $unconfirmed, $product_images] = mng_cards($job, $request['master'], $outside);
    $media = mng_media($request['asset_files'], $apply);
    $replacement_urls = [];
    foreach ($job['replace_images'] ?? [] as $url => $file) $replacement_urls[$url] = $media[$file]['url'];
    $piece = $patch ?? '';
    if ($news_top) {
        $news = get_post(481);
        mng_require($news && $news->post_type === 'post' && $news->post_name === 'slot-news-20261208'
            && $news->post_status === 'publish', 'news_post_mismatch');
        $term = get_term_by('slug', 'industry-news', 'category');
        if (!$term && $apply) {
            $created = wp_insert_term('業界ニュース', 'category', ['slug'=>'industry-news']);
            $term = is_wp_error($created) ? get_term_by('slug','industry-news','category') : get_term($created['term_id'],'category');
        }
        if (!$term && !$apply) $term = (object)['term_id'=>0];
        mng_require($term && !is_wp_error($term) && (!$apply || (int)$term->term_id > 0), 'news_category_missing');
        $attrs = wp_json_encode(['postsToShow'=>5,'displayPostDate'=>true,'order'=>'desc','orderBy'=>'date',
            'categories'=>[['id'=>(int)$term->term_id]]]);
        $archive_url = $term->term_id ? get_category_link($term->term_id) : home_url('/category/industry-news/');
        mng_require(is_string($archive_url) && mng_https($archive_url)
            && wp_parse_url($archive_url, PHP_URL_HOST) === mng_domain(), 'news_archive_url_invalid');
        $piece = minna_news_piece($old, $attrs, esc_url($archive_url));
        if ($apply) {
            if (!has_category((int)$term->term_id, 481)) {
                $result = wp_set_post_categories(481, [(int)$term->term_id], true);
                mng_require(!is_wp_error($result) && has_category((int)$term->term_id, 481), 'news_category_assignment_failed');
            }
            $latest = get_posts(['post_type'=>'post','post_status'=>'publish','numberposts'=>5,
                'category'=>(int)$term->term_id,'orderby'=>'date','order'=>'DESC']);
            foreach ($latest as $post) {
                $url = get_permalink($post);
                mng_require(mng_https($url) && wp_parse_url($url, PHP_URL_HOST) === mng_domain(), 'news_post_url_invalid');
                $news_links[] = $url;
            }
            mng_require(count($news_links) > 0, 'news_category_empty');
        }
    }
    foreach ($media as $filename => $image) $piece = str_replace('asset://' . $filename, $image['url'], $piece);
    mng_require(!str_contains($piece, 'asset://'), 'missing_body_asset');
    if ($cards) $piece = trim($piece) . "\n\n" . implode("\n\n", $cards);
    if ($section) {
        mng_require(in_array($section, mng_refs($piece)['ids'], true), 'patch_section_missing');
        $replacement = $begin . "\n" . trim($piece) . "\n" . $end;
        if ($news_top) {
            $body = substr_replace($old, $replacement, $news_offset, strlen($news_panel));
        } else {
            $body = preg_replace_callback($section_pattern, static fn() => $replacement, $old, 1, $count);
            if (!$count) $body = rtrim($old) . "\n\n" . $replacement;
        }
    } elseif ($patch !== null) {
        $body = trim($piece);
    } else {
        $body = $old . ($cards ? "\n\n" . trim($piece) : '');
    }
    $body = mng_image_replacements($body, $job['replace_images'] ?? [], $media);
    mng_require(trim($body) !== '', 'empty_body');
    $old_refs = mng_refs($old);
    $new_refs = mng_refs($body);
    foreach (['links', 'images', 'embeds'] as $field) {
        $expected = $field === 'images'
            ? array_map(static fn($url) => $replacement_urls[$url] ?? $url, $old_refs[$field])
            : $old_refs[$field];
        if (array_diff($expected, $new_refs[$field])) throw new RuntimeException('existing_' . $field . '_would_be_lost');
    }
    $marker = 'mng-verified-' . substr($request['job_sha'], 0, 24);
    $body .= "\n\n<!-- wp:html -->\n<span id=\"" . $marker . "\" hidden></span>\n<!-- /wp:html -->";
    $after = $before;
    $after['post_content'] = $body;
    $after['post_status'] = ($job['action'] ?? '') === 'edit_draft' ? 'draft' : 'publish';
    $after['post_title'] = $job['title'] ?? $before['post_title'];
    $after['featured'] = isset($job['featured_image']) ? $media[$job['featured_image']]['id'] : $before['featured'];
    $images = array_values(array_intersect(array_column($media, 'url'), $new_refs['images']));
    if (isset($job['featured_image'])) $images[] = $media[$job['featured_image']]['url'];
    $links = array_values(array_filter(array_diff($new_refs['links'], $old_refs['links']), 'mng_https'));
    return ['after' => $after, 'proof' => [
        'marker' => $marker, 'images' => array_values(array_unique($images)), 'body_images' => $new_refs['images'],
        'rendered_images' => array_values(array_unique(array_merge($product_images,
            array_filter(array_diff($new_refs['images'], $old_refs['images']), 'mng_https')))),
        'added_links' => $links, 'affiliate_urls' => $tracking, 'affiliate_unconfirmed' => $unconfirmed,
        'product_ids' => $product_ids, 'news_links' => $news_links, 'minna_new_panel' => $minna_new,
    ]];
}

function mng_equivalent($current, $target) {
    return !array_diff_assoc(array_diff_key($target, ['url' => true]), $current)
        && ($target['url'] === '' || $current['url'] === $target['url']);
}

function mng_partial($current, $before, $after) {
    foreach ($current as $key => $value) {
        if ($key === 'url' && $after['url'] === '') {
            if ($value === '' || (mng_https($value) && wp_parse_url($value, PHP_URL_HOST) === mng_domain())) continue;
        }
        if ($value !== $before[$key] && $value !== $after[$key]) return false;
    }
    return true;
}

function mng_save_post($id, $desired) {
    $current = mng_snapshot($id);
    if ($current['featured'] !== $desired['featured']) {
        if ($desired['featured']) {
            mng_require(set_post_thumbnail($id, $desired['featured']) !== false, 'thumbnail_update_failed');
        } else {
            delete_post_thumbnail($id);
        }
    }
    $fields = [];
    foreach (['post_content', 'post_title', 'post_status', 'post_name'] as $key) {
        if ($current[$key] !== $desired[$key]) $fields[$key] = $desired[$key];
    }
    if ($fields) {
        $saved = wp_update_post(wp_slash(['ID' => $id] + $fields), true);
        mng_require(!is_wp_error($saved) && $saved === $id, 'post_update_failed');
    }
    mng_require(mng_equivalent(mng_snapshot($id), $desired), 'wordpress_readback_mismatch');
}

function mng_public($id, $after, $proof) {
    $current = mng_snapshot($id);
    mng_require(mng_equivalent($current, $after), 'wordpress_readback_mismatch');
    if ($current['post_status'] === 'draft') return '';
    mng_require($current['post_status'] === 'publish', 'wordpress_readback_mismatch');
    $url = $current['url'];
    if (($GLOBALS['mng_request']['job']['action'] ?? '') === 'rewrite_top') {
        $url = home_url('/');
    }
    mng_require(mng_https($url) && wp_parse_url($url, PHP_URL_HOST) === mng_domain(), 'public_url_invalid');
    require_once ABSPATH . 'wp-admin/includes/post.php';
    foreach ([false, true] as $fresh) {
        $response = wp_safe_remote_get($fresh ? add_query_arg('mng_verify', $proof['marker'], $url) : $url, [
            'timeout' => 18, 'redirection' => 0, 'limit_response_size' => 3_000_000,
            'headers' => ['Cache-Control' => 'no-cache'],
        ]);
        if (!is_wp_error($response) && wp_remote_retrieve_response_code($response) === 200) {
            $rendered = wp_remote_retrieve_body($response);
            $refs = mng_refs($rendered);
            $news_ok = true;
            if (!empty($proof['news_links'])) {
                $news_ok = preg_match_all('~<div\b[^>]*\sid=["\']industry-news["\'][^>]*>.*?</div>~is',
                    $rendered, $panels) === 1;
                if ($news_ok) {
                    $tags = new WP_HTML_Tag_Processor($panels[0][0]);
                    $news_ok = $tags->next_tag(['class_name'=>'wp-block-latest-posts'])
                        && !array_diff($proof['news_links'], mng_refs($panels[0][0])['links']);
                }
            }
            if ($news_ok && (empty($proof['minna_new_panel']) || minna_new_panel_verified($rendered))
                && in_array($proof['marker'], $refs['ids'], true)
                && !array_diff($proof['added_links'], $refs['links'])
                && !array_diff($proof['affiliate_urls'], $refs['links'])
                && !array_diff($proof['rendered_images'], $refs['images'])) break;
        }
        if ($fresh) throw new RuntimeException('public_body_image_or_links_unverified');
    }
    foreach ($proof['images'] as $image) {
        $response = wp_safe_remote_get($image, ['timeout' => 15, 'redirection' => 0, 'limit_response_size' => 128]);
        mng_require(!is_wp_error($response) && wp_remote_retrieve_response_code($response) === 200
            && str_starts_with((string) wp_remote_retrieve_header($response, 'content-type'), 'image/'),
            'public_image_unverified');
    }
    return $url;
}

function mng_receipt($status, $record, $url = '') {
    $proof = $record['proof'];
    return [
        'status' => $status, 'post_id' => $record['id'], 'url' => $url,
        'wp_status' => $record[$status === 'restored' ? 'before' : 'after']['post_status'],
        'body_images' => count($proof['body_images']), 'featured_image' => $record['after']['featured'],
        'added_links' => count($proof['added_links']),
        'pochipp_products' => $proof['product_ids'], 'affiliate_links' => count($proof['affiliate_urls']),
        'affiliate_unconfirmed' => $proof['affiliate_unconfirmed'],
    ];
}

function mng_restore($path, $record) {
    $id = $record['id'];
    mng_require(current_user_can('edit_post', $id), 'wordpress_edit_permission');
    mng_require(mng_partial(mng_snapshot($id), $record['before'], $record['after']), 'restore_concurrent_edit');
    mng_save_post($id, $record['before']);
    $record['status'] = 'restored';
    mng_save($path, $record);
    return mng_receipt('restored', $record, $record['before']['url']);
}

function mng_job($request) {
    // WP-CLI can evaluate this file inside a method scope, where a local
    // variable does not populate the request used by the helper functions.
    $GLOBALS['mng_request'] = $request;
    $domain = mng_domain();
    mng_require($domain !== '' && wp_parse_url(site_url(), PHP_URL_HOST) === $domain, 'site_mismatch');
    mng_require(wp_parse_url(home_url(), PHP_URL_HOST) === $domain, 'wordpress_home_mismatch');
    mng_require(current_user_can('publish_posts') && current_user_can('unfiltered_html'), 'wordpress_user_capability');
    $job = $request['job'];
    $operation = $request['operation'];
    $journal = $request['journal'];
    mng_require(!is_link($journal), 'journal_symlink');
    $record = is_file($journal) ? mng_json($journal) : null;
    if ($operation === 'restore') {
        mng_require($record, 'journal_missing');
        return mng_restore($journal, $record);
    }
    if ($operation === 'verify') {
        mng_require($record && $record['status'] !== 'restored', 'journal_not_applied');
        $url = mng_public($record['id'], $record['after'], $record['proof']);
        return mng_receipt('verified', $record, $url);
    }
    if ($record) {
        mng_require(hash_equals($record['job_sha'], $request['job_sha']), 'job_id_reused');
        if ($record['status'] === 'verified') return mng_receipt('already_verified', $record, $record['url']);
        mng_require($record['status'] === 'pending', 'restored_job_requires_new_id');
        if ($operation === 'check') return ['status' => 'ready', 'post_id' => $record['id'], 'pending_recovery' => true];
    } else {
        $id = mng_find($job, $request['job_sha']);
        mng_require($id ? current_user_can('edit_post', $id) : current_user_can('edit_posts'), 'wordpress_edit_permission');
        $initial = [
            'post_title' => $job['title'] ?? '', 'post_name' => $job['slug'],
            'post_content' => '', 'post_status' => 'draft', 'featured' => 0, 'url' => '',
        ];
        $before = $id ? mng_snapshot($id) : $initial;
        // Validate source and products before importing media or creating a post.
        $checked = mng_plan($request, $before, false);
        if ($operation === 'check') {
            return ['status' => 'ready', 'post_id' => $id, 'wp_status' => $before['post_status'],
                'assets' => count($request['asset_files']), 'pochipp_products' => $checked['proof']['product_ids'],
                'affiliate_links' => count($checked['proof']['affiliate_urls']),
                'affiliate_unconfirmed' => $checked['proof']['affiliate_unconfirmed']];
        }
        $plan = mng_plan($request, $before, true);
        if (!$id) {
            $id = wp_insert_post(wp_slash(['post_type' => 'post', 'post_author' => get_current_user_id(),
                'post_status' => 'draft', 'post_title' => $initial['post_title'], 'post_name' => $initial['post_name'],
                'meta_input' => ['_mng_editorial_create' => $request['job_sha']]]), true);
            mng_require(!is_wp_error($id) && $id && mng_equivalent(mng_snapshot($id), $initial), 'draft_create_failed');
        }
        $record = $plan + ['id' => $id, 'job' => $job, 'job_sha' => $request['job_sha'],
            'status' => 'pending', 'before' => $before, 'created_at' => gmdate('c')];
        mng_save($journal, $record);
    }
    $id = $record['id'];
    mng_require(current_user_can('edit_post', $id), 'wordpress_edit_permission');
    require_once ABSPATH . 'wp-admin/includes/post.php';
    mng_require(!wp_check_post_lock($id), 'wordpress_editor_lock');
    try {
        $current = mng_snapshot($id);
        mng_require(mng_partial($current, $record['before'], $record['after']), 'wordpress_concurrent_edit');
        if (!mng_equivalent($current, $record['after'])) mng_save_post($id, $record['after']);
        $record['url'] = mng_public($id, $record['after'], $record['proof']);
        $record['status'] = 'verified';
        mng_save($journal, $record);
        return mng_receipt('verified', $record, $record['url']);
    } catch (Throwable $error) {
        try {
            mng_restore($journal, $record);
        } catch (Throwable $restore_error) {
            return ['status' => 'recovery_required', 'post_id' => $id, 'reason' => mng_error($error),
                'recovery_reason' => mng_error($restore_error)];
        }
        return ['status' => 'verification_failed_restored', 'post_id' => $id, 'reason' => mng_error($error)];
    }
}

function mng_error($error) {
    return $error instanceof RuntimeException && preg_match('/^[a-z_]+$/D', $error->getMessage())
        ? $error->getMessage() : get_class($error);
}

if (defined('WP_CLI') && WP_CLI) {
    try {
        $mng_request = mng_json($args[0]);
        $output = mng_job($mng_request);
    } catch (Throwable $error) {
        $output = ['status' => 'error', 'reason' => mng_error($error)];
    }
    WP_CLI::line('MNG: ' . wp_json_encode($output, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
}
