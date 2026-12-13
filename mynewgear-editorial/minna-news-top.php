<?php
// Pure scoped transformation of the legacy Minna homepage news panel.
function minna_news_section($html) {
    $pattern = '~<section\b(?=[^>]*\sid=["\']mh-news["\'])[^>]*>(?:(?!<section\b).)*?</section\s*>~is';
    if (preg_match_all($pattern, $html, $matches, PREG_OFFSET_CAPTURE) !== 1) {
        throw new RuntimeException('minna_news_panel_missing_or_ambiguous');
    }
    return [$pattern, $matches[0][0][0], $matches[0][0][1]];
}

function minna_news_piece($html, $attrs, $archive_url) {
    [, $section, $offset] = minna_news_section($html);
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
