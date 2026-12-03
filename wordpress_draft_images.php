<?php
// Change only the selected image slots in a specific draft.
function conoha_image_slot($body, $asset, $media) {
    $name = $asset['filename'];
    $slot = substr($name, 0, -5);
    $marker = '<!-- conoha-image:' . $slot . ' -->';
    $open = '<!-- conoha-image-start:' . $slot . ' -->';
    $close = '<!-- conoha-image-end:' . $slot . ' -->';
    $managed = '~' . preg_quote($open, '~') . '.*?' . preg_quote($close, '~') . '~s';
    $has_managed = str_contains($body, $open) || str_contains($body, $close);
    $count = preg_match_all($managed, $body, $matches, PREG_OFFSET_CAPTURE);
    if ($count === false || $count > 1 || ($has_managed && $count !== 1)
        || ($has_managed && (substr_count($body, $open) !== 1 || substr_count($body, $close) !== 1))) {
        conoha_fail('ambiguous_image_slot');
    }
    $placeholder = substr_count($body, $marker);
    if ($placeholder > 1 || ($count && $placeholder)) conoha_fail('ambiguous_image_slot');
    $img = '<img src="' . esc_url($media['url']) . '" class="wp-image-' . $media['id'] . '" alt=""/>';
    $link = esc_url($asset['link']);
    $block = '<!-- wp:image ' . wp_json_encode(['id' => $media['id'], 'linkDestination' => 'custom'])
        . ' -->' . "\n" . '<figure class="wp-block-image"><a href="' . $link . '">' . $img . '</a></figure>'
        . "\n" . '<!-- /wp:image -->';
    if ($count) {
        [$old, $start] = $matches[0][0];
        // A managed block may have been edited after the previous import. Reuse the
        // legacy editor to preserve a caption, alt text, and an unchanged link.
        $inner = substr($old, strlen($open), -strlen($close));
        $body_image = new WP_HTML_Tag_Processor($inner);
        if (!$body_image->next_tag('IMG')) conoha_fail('image_slot_missing');
        $asset['replace_src'] = $body_image->get_attribute('src');
        unset($asset['replace_alt']);
        $updated = conoha_legacy_image($inner, $asset, $media, $open, $close, true);
        return substr_replace($body, $updated, $start, strlen($old));
    }
    if ($placeholder) return str_replace($marker, $open . $block . $close, $body);
    return conoha_legacy_image($body, $asset, $media, $open, $close, false);
}

function conoha_legacy_image($body, $asset, $media, $open, $close, $managed) {
    // Match the enclosing image block, figure, or standalone image without
    // parsing and reserializing unrelated Gutenberg or HTML markup.
    $tag = '"[^"]*"|\'[^\']*\'|[^\'"<>]';
    $image = '<img\b(?:' . $tag . ')*>';
    $anchor = '<a\b(?:' . $tag . ')*>\s*' . $image . '\s*</a\s*>';
    $pattern = '~<!-- wp:image(?:\s+.*?)?\s*-->.*?<!-- /wp:image -->'
        . '|<figure\b(?:' . $tag . ')*>.*?</figure\s*>'
        . '|' . $anchor . '|' . $image . '~is';
    $found = [];
    if (preg_match_all($pattern, $body, $parts, PREG_OFFSET_CAPTURE) === false) {
        conoha_fail('image_markup_invalid');
    }
    foreach ($parts[0] as [$part, $offset]) {
        $html = new WP_HTML_Tag_Processor($part);
        while ($html->next_tag('IMG')) {
            $src = $html->get_attribute('src');
            if (!is_string($src)) continue;
            if (isset($asset['replace_src'])) {
                if ($src !== $asset['replace_src'] || (isset($asset['replace_alt'])
                    && $html->get_attribute('alt') !== $asset['replace_alt'])) continue;
            } elseif (!in_array($src, [$asset['filename'], './' . $asset['filename'],
                                         'images/' . $asset['filename'], './images/' . $asset['filename']], true)) {
                continue;
            }
            $found[] = [$part, $offset];
        }
    }
    if (count($found) !== 1) conoha_fail(count($found) ? 'ambiguous_image_slot' : 'image_slot_missing');
    [$part, $offset] = $found[0];
    if ($managed && $part !== $body) conoha_fail('image_markup_invalid');
    if (preg_match_all('~' . $image . '~i', $part, $pictures) !== 1
            || preg_match('~<picture\b|<source\b~i', $part)) {
        conoha_fail('ambiguous_image_slot');
    }
    $existing = $pictures[0][0];
    $html = new WP_HTML_Tag_Processor($existing);
    $html->next_tag('IMG');
    foreach (preg_split('/\s+/', (string) $html->get_attribute('class'), -1, PREG_SPLIT_NO_EMPTY) as $class) {
        if (preg_match('/^wp-image-[0-9]+$/', $class)) $html->remove_class($class);
    }
    foreach (['srcset', 'sizes', 'width', 'height', 'data-src', 'data-srcset', 'data-lazy-src', 'data-lazy-srcset'] as $attribute) {
        $html->remove_attribute($attribute);
    }
    $html->set_attribute('src', $media['url']);
    $html->add_class('wp-image-' . $media['id']);
    $updated = $html->get_updated_html();
    $anchor_markup = null;
    if (preg_match('~' . $anchor . '~i', $part, $linked, PREG_OFFSET_CAPTURE)) {
        [$anchor_markup, $anchor_offset] = $linked[0];
        $existing_link = new WP_HTML_Tag_Processor($anchor_markup);
        $existing_link->next_tag('A');
        $href = $existing_link->get_attribute('href');
        if ($href !== $asset['link']) {
            $src = (new WP_HTML_Tag_Processor($existing));
            $src->next_tag('IMG');
            if ($href !== $src->get_attribute('src')
                && !preg_match('~^https://(?:www\.)?(?:japantrunkroom\.com/[A-Za-z0-9/_-]+|kase3535\.com/[a-z0-9-]+/[a-z0-9-]+/[0-9]+|hello-storage\.com/[a-z0-9-]+/[a-z0-9-]+/detail/[0-9]+|spalab-chintai\.uk-corp\.co\.jp/detail/[0-9]+)/?$~D', (string) $href)) {
                conoha_fail('existing_image_link_conflict');
            }
            $existing_link->set_attribute('href', $asset['link']);
            $anchor_updated = $existing_link->get_updated_html();
            $updated = substr_replace($anchor_updated, $updated, strpos($anchor_updated, $existing), strlen($existing));
        }
    } else {
        // Do not nest a link or edit shared markup wrapped by another link.
        $preceding = substr($body, 0, $offset) . substr($part, 0, strpos($part, $existing));
        if (preg_match('~<a\b[^>]*>(?:(?!</a\s*>).)*\z~is', $preceding)) {
            conoha_fail('unsupported_image_link_markup');
        }
        $updated = '<a href="' . esc_url($asset['link']) . '">' . $updated . '</a>';
    }
    $updated_part = isset($anchor_updated)
        ? substr_replace($part, $updated, $anchor_offset, strlen($anchor_markup))
        : substr_replace($part, $updated, strpos($part, $existing), strlen($existing));
    $updated_part = preg_replace_callback('~^<!-- wp:image(?:\s+(\{.*?\}))?\s*-->~s',
        function ($match) use ($media) {
            $attrs = isset($match[1]) ? json_decode($match[1], true, 32, JSON_THROW_ON_ERROR) : [];
            $attrs['id'] = $media['id'];
            $attrs['linkDestination'] = 'custom';
            return '<!-- wp:image ' . serialize_block_attributes($attrs) . ' -->';
        }, $updated_part);
    return substr_replace($body, $open . $updated_part . $close, $offset, strlen($part));
}

function conoha_draft_images($input) {
    global $wpdb;
    $dir = $input['directory'];
    $manifest = json_decode(file_get_contents($dir . '/article.json'), true, 32, JSON_THROW_ON_ERROR);
    if ($input['domain'] !== 'trunkroom-navi.click' || $manifest['site'] !== 'trunkroom') conoha_fail('site_mismatch');
    if (isset($manifest['post_id'])) {
        $id = $manifest['post_id'];
    } else {
        $ids = $wpdb->get_col($wpdb->prepare("SELECT ID FROM {$wpdb->posts} WHERE post_name = %s
            AND post_type IN ('post','page') LIMIT 2", $manifest['slug']));
        if ($wpdb->last_error || count($ids) !== 1) conoha_fail('image_target_slug_missing_or_ambiguous');
        $id = (int) $ids[0];
    }
    $post = get_post($id);
    if (!$post || $post->post_type !== 'post' || $post->post_status !== 'draft') conoha_fail('image_target_not_draft');
    if (!current_user_can('edit_post', $id)) conoha_fail('wordpress_user_capability');
    $expected_body = $post->post_content;
    $expected_cover = (int) get_post_thumbnail_id($id);
    // Resolve all slots and links before importing any media.
    $preview = $expected_body;
    foreach ($manifest['assets'] as $asset) {
        if ($asset['filename'] !== 'cover.webp') {
            $preview = conoha_image_slot($preview, $asset, ['id' => 0, 'url' => 'https://trunkroom-navi.click/image-preview.webp']);
        }
    }
    foreach ($manifest['assets'] as $asset) {
        $image = getimagesize($dir . '/' . $asset['filename']);
        if (($image['mime'] ?? '') !== 'image/webp') conoha_fail('image_media_format');
    }
    foreach ([$wpdb->posts, $wpdb->postmeta] as $table) {
        $engine = $wpdb->get_var($wpdb->prepare(
            'SELECT ENGINE FROM information_schema.TABLES WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = %s', $table
        ));
        if ($engine !== 'InnoDB') conoha_fail('image_update_requires_transaction');
    }
    $media = conoha_media($manifest['assets'], $dir, $input['domain'], false);
    $body = $expected_body;
    foreach ($manifest['assets'] as $asset) {
        if ($asset['filename'] !== 'cover.webp') $body = conoha_image_slot($body, $asset, $media[$asset['filename']]);
    }
    $cover = $media['cover.webp']['id'] ?? $expected_cover;
    // Use a row lock and edit only post_content / _thumbnail_id. A concurrent
    // edit or publication after the initial read aborts the update.
    if ($wpdb->query('START TRANSACTION') === false) conoha_fail('image_transaction_failed');
    try {
        $locked = $wpdb->get_row($wpdb->prepare(
            "SELECT post_type, post_status, post_content FROM {$wpdb->posts} WHERE ID = %d FOR UPDATE", $id
        ));
        if ($wpdb->last_error || !$locked || $locked->post_type !== 'post' || $locked->post_status !== 'draft'
            || $locked->post_content !== $expected_body) throw new RuntimeException('image_target_changed');
        $old_values = $wpdb->get_col($wpdb->prepare(
            "SELECT meta_value FROM {$wpdb->postmeta} WHERE post_id = %d AND meta_key = '_thumbnail_id' FOR UPDATE", $id
        ));
        if ($wpdb->last_error || count($old_values) > 1
            || (int) ($old_values[0] ?? 0) !== $expected_cover) throw new RuntimeException('image_target_changed');
        if ($body !== $expected_body && $wpdb->update($wpdb->posts, ['post_content' => $body], ['ID' => $id]) !== 1) {
            throw new RuntimeException('image_body_save_failed');
        }
        if ($cover !== $expected_cover) {
            $updated = $old_values
                ? $wpdb->update($wpdb->postmeta, ['meta_value' => (string) $cover], ['post_id' => $id, 'meta_key' => '_thumbnail_id'])
                : $wpdb->insert($wpdb->postmeta, ['post_id' => $id, 'meta_key' => '_thumbnail_id', 'meta_value' => (string) $cover]);
            if ($updated !== 1) throw new RuntimeException('image_cover_save_failed');
        }
        if ($wpdb->query('COMMIT') === false) throw new RuntimeException('image_commit_failed');
    } catch (Throwable $error) {
        $wpdb->query('ROLLBACK');
        $message = $error->getMessage();
        conoha_fail(preg_match('/^image_[a-z_]+$/', $message) ? $message : 'image_update_failed');
    }
    clean_post_cache($id);
    $post = get_post($id);
    if (!$post || $post->post_status !== 'draft' || $post->post_content !== $body
        || (int) get_post_thumbnail_id($id) !== $cover) conoha_fail('image_readback_mismatch');
    conoha_reply(['id' => $id, 'status' => 'draft', 'images' => $media, 'featured_media' => $cover]);
}

function conoha_inspect_images($id) {
    $post = get_post($id);
    if (!$post || $post->post_type !== 'post' || $post->post_status !== 'draft') conoha_fail('image_target_not_draft');
    if (!current_user_can('edit_post', $id)) conoha_fail('wordpress_user_capability');
    $images = [];
    $html = new WP_HTML_Tag_Processor($post->post_content);
    while ($html->next_tag('IMG')) {
        $src = $html->get_attribute('src');
        // Only WordPress media and relative files are useful as selectors.
        if (is_string($src) && preg_match('~^(?:https://trunkroom-navi\.click/wp-content/uploads/|(?:\./)?(?:images/)?)[A-Za-z0-9/._%-]+$~D', $src)) {
            $images[] = ['src' => $src, 'alt' => $html->get_attribute('alt')];
        }
    }
    preg_match_all('~<!-- conoha-image(?:-start)?:([a-z-]+) -->~', $post->post_content, $slots);
    conoha_reply(['id' => $id, 'slug' => $post->post_name, 'status' => 'draft',
                  'featured_media' => (int) get_post_thumbnail_id($id), 'slots' => $slots[1], 'images' => $images]);
}
