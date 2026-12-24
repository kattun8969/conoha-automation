<?php
require __DIR__ . '/mynewgear_editorial.php';
function check_new($cond, $label) { if (!$cond) throw new RuntimeException($label); }
function reject_new($text, $label) {
    try { minna_new_panel_plan($text); }
    catch (RuntimeException $e) { check_new($e->getMessage() === $label, $e->getMessage()); return; }
    throw new RuntimeException('Unexpected success');
}
$panel = '<section class="mh-panel mh-catalog" id="mh-new"><h2>今月の新台</h2><div class="mh-grid">';
foreach (minna_new_panel_legacy_paths() as $i => $path) {
    $panel .= '<article class="mh-card" data-search="keep-' . $i . '"><a class="mh-card-main" href="' . $path . '">'
        . '<img src="https://example.test/image-' . $i . '.webp" alt=""><strong>keep-' . $i . '</strong></a>'
        . '<small>導入予定 12月' . ($i === 4 ? '21' : '7') . '日</small></article>';
}
$panel .= '</div></section>';
$before = '<!-- wp:html --><section id="else">Keep untouched</section>' . $panel
    . '<style>#mh-new .mh-card small{display:none!important}#mh-news{display:none!important}</style><!-- /wp:html -->';
[$old, $after] = minna_new_panel_plan($before);
check_new(str_contains($old, $panel), 'raw original panel retained until journaled edit');
check_new(!str_contains($old, '#mh-new .mh-card small{display:none!important}'), 'remove exact stale label style');
check_new(str_contains($old, '#mh-news{display:none!important}'), 'keep other style');
check_new(str_contains($old, '<section id="else">Keep untouched</section>'), 'keep unrelated content');
check_new(minna_new_panel_verified($after), 'seven verified cards');
foreach (range(0,4) as $i) {
    check_new(substr_count($after, 'data-search="keep-' . $i . '"') === 1, 'preserve search alias');
    check_new(substr_count($after, 'src="https://example.test/image-' . $i . '.webp"') === 1, 'preserve original media');
}
$canonical = str_replace($panel, $after, $old);
check_new(minna_new_panel_verified($canonical), 'whole page visibility proof');
check_new(!minna_new_panel_verified($canonical . '<style>#mh-new .mh-card small{display:none!important}</style>'), 'hidden labels fail');
reject_new($before . $panel, 'minna_new_panel_missing_or_ambiguous');
reject_new(str_replace('<h2>', '<section><h2>', $before), 'minna_new_panel_missing_or_ambiguous');
reject_new(str_replace('<h2>', '<!-- wp:html --><h2>', $before), 'minna_new_panel_block_boundary');
reject_new(str_replace('導入予定 12月7日','異なる日付',$before), 'minna_new_panel_date_conflict');
reject_new(str_replace('/slot-machines/bancho-banzuke/','/unknown/',$before), 'minna_new_panel_expected_card_missing');
reject_new($canonical, 'minna_new_panel_card_structure');
echo "Minna new-panel preservation checks passed.\n";
