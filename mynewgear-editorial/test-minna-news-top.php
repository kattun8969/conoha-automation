<?php
require __DIR__ . '/minna-news-top.php';
function verify($condition, $msg) { if (!$condition) throw new RuntimeException($msg); }
$panel='<section class="mh-panel" id="mh-news"><h2 id="minna-top-news">スロット業界ニュース</h2><div id="minna-news-list"><article><section id="nested"><a href="https://example.com/source">既存記事</a></section></article><section class="minna-content"><article>旧記事</article></section></div></section>';
$attrs='{"postsToShow":5,"displayPostDate":true,"order":"desc","orderBy":"date","categories":[{"id":42}]}';
foreach (['', '<!-- wp:html -->'] as $start) {
    $end=$start ? '<!-- /wp:html -->' : '';
    $old=$start.'<section id="mh-before">before</section>'.$panel.'<section id="mh-after">after</section>'.$end;
    [$section,$offset] = minna_news_section($old);
    verify($section === $panel,'section scope');
    $piece=minna_news_piece($old,$attrs,'https://kajiplus.info/category/industry-news/');
    $new=substr_replace($old,$piece,$offset,strlen($section));
    verify(str_contains($new,'<section id="mh-before">before</section>') && str_contains($new,'<section id="mh-after">after</section>'),'other panels retained');
    verify(substr_count($new,'id="mh-news"')===1 && substr_count($new,'id="minna-top-news"')===1,'anchor preservation');
    verify(str_contains($new,'<details class="minna-news-archive"><summary>過去のニュース</summary><div id="minna-news-list">'),'archive retained');
    verify(str_contains($new,'href="https://example.com/source"'),'old links retained');
    verify(substr_count($new,'<!-- wp:latest-posts '.$attrs.' /-->')===1,'dynamic block installed');
    verify(substr_count($new,'<!-- wp:html -->')===substr_count($new,'<!-- /wp:html -->'),'HTML block counts');
    if ($start) verify(str_contains($new,'<!-- /wp:html -->'."\n".'<!-- wp:latest-posts '.$attrs.' /-->'."\n".'<!-- wp:html -->'),'dynamic block not inside HTML block');
    try { minna_news_piece($new,$attrs,'https://kajiplus.info/category/industry-news/'); }
    catch (RuntimeException $e) { verify($e->getMessage()==='minna_news_panel_structure','duplicate rejection reason'); continue; }
    throw new RuntimeException('duplicate install accepted');
}
foreach (['<section id="other"></section>',$panel.$panel,str_replace('</section></article>','</article>',$panel)] as $bad) {
    try { minna_news_piece($bad,$attrs,'https://kajiplus.info/category/industry-news/'); }
    catch (RuntimeException $e) { continue; }
    throw new RuntimeException('ambiguous panel accepted');
}
echo "minna_news_top fixture ok\n";
