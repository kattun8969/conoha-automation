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

// Read-only Yahoo native search; fixed probe or validated query. No post writes or credential output.
if (in_array($mode,['pochipp_yahoo_ge7_probe','pochipp_yahoo_search'],true)) {
    if ($input['domain'] !== 'mynewgear.cyou' || wp_parse_url(home_url(), PHP_URL_HOST) !== 'mynewgear.cyou'
        || !current_user_can('publish_posts') || !post_type_exists('pochipps') || !shortcode_exists('pochipp')
        || !function_exists('POCHIPP\\get_searched_data_from_yahoo_api'))
        conoha_fail('pochipp_yahoo_probe_unavailable');
    $fixed=$mode==='pochipp_yahoo_ge7_probe';
    $query=$fixed?'BOSS GE-7':($input['query']??'');
    if (!is_string($query)||trim($query)===''||mb_strlen($query)>100
        ||preg_match('~[\\x00-\\x1f<>]|://~u',$query)) conoha_fail('pochipp_query');
    $needle=preg_replace('/[^a-z0-9]/','',strtolower($query));
    $http=[];
    $observer=static function($response,$context,$class,$args,$url) use (&$http) {
        if ($context !== 'response' || count($http)>=3) return;
        $parts=wp_parse_url($url);
        if (($parts['host']??'')!=='shopping.yahooapis.jp'
            || ($parts['path']??'')!=='/ShoppingWebService/V3/itemSearch') return;
        parse_str($parts['query']??'', $params);
        $http[]=['appid_sent'=>!empty($params['appid']),
          'http_code'=>is_wp_error($response)?0:(int)wp_remote_retrieve_response_code($response),
          'transport_failure'=>is_wp_error($response)];
    };
    add_action('http_api_debug',$observer,10,5);
    $candidates=[]; $outcome='exception'; $raw_count=0;
    try {
        $results=\POCHIPP\get_searched_data_from_yahoo_api($query);
        if (is_array($results) && !isset($results['error']) && count($results)<=100) {
            $raw_count=count($results);
            $outcome=$raw_count?'returned_candidates':'empty';
            foreach ($results as $r) {
                if (!is_array($r) || ($r['searched_at']??'')!=='yahoo') continue;
                $title=$r['title']??''; $code=$r['yahoo_itemcode']??'';
                if (!is_string($title) || mb_strlen($title)>300 || preg_match('~[\\x00-\\x1f<>]|://~u',$title)
                    || ($fixed && (!preg_match('/(?<![A-Za-z0-9])GE[- ]?7(?![A-Za-z0-9])/i',$title)
                    || preg_match('/中古|used|ジャンク|ケース|アダプターのみ/iu',$title)))
                    || !is_string($code) || !preg_match('/^[A-Za-z0-9_.:-]{1,160}$/D',$code)) continue;
                $u=wp_parse_url($r['yahoo_detail_url']??'');
                $i=wp_parse_url($r['image_url']??'');
                $ih=strtolower($i['host']??'');
                if (($u['scheme']??'')!=='https' || ($u['host']??'')!=='store.shopping.yahoo.co.jp'
                    || !empty($u['user']) || !empty($u['pass']) || !empty($u['port'])) continue;
                $image=($i['scheme']??'')==='https' && empty($i['user']) && empty($i['pass']) && empty($i['port'])
                    && ($ih==='item-shopping.c.yimg.jp'||str_ends_with($ih,'.yimg.jp')||str_ends_with($ih,'.yahoo.co.jp'));
                $candidates[]=['title'=>$title,'yahoo_itemcode'=>$code,'image'=>$image];
            }
        } else { $outcome='failed'; }
    } catch (\Throwable $e) { $outcome='exception'; }
    finally { remove_action('http_api_debug',$observer,10); }
    $ids=get_posts(['post_type'=>'pochipps','post_status'=>array_values(get_post_stati()),
        'fields'=>'ids','numberposts'=>501,'suppress_filters'=>true]);
    if (count($ids)>500) conoha_fail('pochipp_duplicate_scan_limit');
    $existing=[];
    foreach ($ids as $id) {
        $post=get_post($id);
        if (!$post) continue;
        $norm=preg_replace('/[^a-z0-9]/','',strtolower($post->post_title));
        if (($fixed && ($post->post_name==='boss-ge-7'||$post->post_name==='boss-ge-7__trashed'||str_contains($norm,'bossge7'))) ||
            (!$fixed && strlen($needle)>=6 && str_contains($norm,$needle)))
            $existing[]=['id'=>(int)$id,'status'=>$post->post_status];
    }
    conoha_reply(['id'=>0,'status'=>'verified','image_count'=>0,'probe'=>[
      'kind'=>'yahoo_native_search_not_registration','marker'=>$fixed?'pochipp_yahoo_ge7_v1':'pochipp_yahoo_search_v1',
      'outcome'=>$outcome,'query'=>$query,'http_observed'=>count($http)>0,'requests'=>$http,
      'raw_count'=>$raw_count,'candidates'=>$candidates,'existing'=>$existing]]);
    return;
}

// Read-only, fixed single-SKU diagnosis. No calls to wp_insert_post/wp_update_post.
if ($mode === 'pochipp_diagnose') {
    if ($input['domain'] !== 'mynewgear.cyou' || wp_parse_url(home_url(), PHP_URL_HOST) !== 'mynewgear.cyou'
        || !current_user_can('publish_posts') || !post_type_exists('pochipps') || !shortcode_exists('pochipp')
        || !function_exists('POCHIPP\\get_searched_data_from_rakuten_api'))
        conoha_fail('pochipp_probe_unavailable');
    $query = 'BOSS GE-7';
    $version = get_file_data(WP_PLUGIN_DIR . '/pochipp/pochipp.php', ['version'=>'Version'])['version'] ?? '';
    if (!preg_match('/^[0-9]+(?:\.[0-9]+){1,3}$/D',$version)) $version = 'unknown';
    $http = [];
    $observer = static function($response,$context,$class,$args,$url) use (&$http) {
        if ($context !== 'response' || count($http) >= 3) return;
        $parts=wp_parse_url($url); $host=strtolower($parts['host']??'');
        if (!in_array($host,['openapi.rakuten.co.jp','app.rakuten.co.jp'],true)) return;
        $path=$parts['path']??'';
        if (!preg_match('~/(?:IchibaItem/Search|IchibaItemSearch)(?:/([0-9]{8}))?/?$~D',$path,$m)) return;
        parse_str($parts['query']??'', $params);
        if (is_array($args['body']??null)) $params += $args['body'];
        $headers=array_change_key_case(is_array($args['headers']??null)?$args['headers']:[],CASE_LOWER);
        $code = is_wp_error($response) ? 0 : (int)wp_remote_retrieve_response_code($response);
        $body = is_wp_error($response) ? [] : json_decode(wp_remote_retrieve_body($response),true);
        $upstream = is_array($body)?($body['error']??$body['code']??null):null;
        $allowed=['wrong_parameter','not_found','too_many_requests','unauthorized','forbidden',
          'system_error','service_unavailable','invalid_application_id','invalid_access_key'];
        $http[]=['host'=>$host,'api_version'=>$m[1]??'unknown',
          'application_id_sent'=>!empty($params['applicationId'])||!empty($headers['applicationid']),
          'access_key_sent'=>!empty($params['accessKey'])||!empty($headers['accesskey']),
          'http_code'=>$code,'transport_failure'=>is_wp_error($response),
          'error_class'=>in_array($upstream,$allowed,true)?$upstream:($upstream===null?'none':'other')];
    };
    add_action('http_api_debug',$observer,10,5);
    try {
        $results=\POCHIPP\get_searched_data_from_rakuten_api($query);
        $native=['outcome'=>!is_array($results)||isset($results['error'])||count($results)>100?
          'failed':(count($results)>0?'returned_candidates':'empty')];
    } catch (\Throwable $e) {
        $native=['outcome'=>'exception'];
    } finally { remove_action('http_api_debug',$observer,10); }
    $native['http_observed']=count($http)>0;
    $native['requests']=$http;
    // Same merchant URL and exact model as the failed #6 job. No affiliate redirect requested.
    $url='https://item.rakuten.co.jp/ikeshibu/141955/';
    $res=wp_safe_remote_get($url,['timeout'=>20,'redirection'=>0,'limit_response_size'=>2000000]);
    $merchant=['http_code'=>is_wp_error($res)?0:(int)wp_remote_retrieve_response_code($res)];
    if ($merchant['http_code']===200) {
        $tags=new WP_HTML_Tag_Processor(wp_remote_retrieve_body($res)); $meta=[];
        while($tags->next_tag('META')) {
            $p=$tags->get_attribute('property'); $v=$tags->get_attribute('content');
            if(is_string($p)&&is_string($v)&&in_array($p,['og:title','og:image','og:url'],true)&&!isset($meta[$p])) $meta[$p]=$v;
        }
        $label=$meta['og:title']??''; $image=$meta['og:image']??'';
        $u=wp_parse_url($image); $host=strtolower($u['host']??''); $path=$u['path']??null;
        $merchant += [
          'title_valid'=>trim($label)!==''&&mb_strlen($label)<=300&&!preg_match('~[\x00-\x1f<>]|://~u',$label),
          'exact_model'=>boolval(preg_match('~(?<![A-Za-z0-9])GE\-7(?![A-Za-z0-9])~i',$label)),
          'condition_allowed'=>!preg_match('/中古|used|ジャンク/iu',$label),
          'image_origin_allowed'=>($u['scheme']??'')==='https'&&empty($u['user'])&&empty($u['pass'])&&empty($u['port'])
              &&($host==='image.rakuten.co.jp'||str_ends_with($host,'.rakuten.co.jp')||str_ends_with($host,'.rakuten.ne.jp')),
          'seller_path_match'=>is_string($path)&&str_contains($path,'/ikeshibu/'),
          'canonical_present'=>isset($meta['og:url']),
          'canonical_match_or_absent'=>!isset($meta['og:url'])||rtrim(strtok($meta['og:url'],'?'),'/')===rtrim($url,'/'),
          'source_metadata_only'=>true
        ];
    }
    conoha_reply(['id'=>0,'status'=>'verified','image_count'=>0,
        'probe'=>['kind'=>'diagnostic_not_registration','release_marker'=>'pochipp_ge7_diagnostic_v1_20261225','query'=>$query,'plugin_version'=>$version,'native'=>$native,'merchant'=>$merchant]]);
    return;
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

function pochipp_verify_refs($html) {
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

function pochipp_verify_https($url) {
    $parts = wp_parse_url($url);
    return $parts && ($parts['scheme'] ?? '') === 'https' && !empty($parts['host'])
        && empty($parts['user']) && empty($parts['pass']) && empty($parts['port']);
}

function pochipp_verify_affiliate_provider($url) {
    if (!pochipp_verify_https($url)) return null;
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



// Register only a previously observed, exact Yahoo candidate. Reuse native settings and output.
if ($mode === 'pochipp_yahoo_register') {
    if ($input['domain'] !== 'mynewgear.cyou' || wp_parse_url(home_url(),PHP_URL_HOST)!=='mynewgear.cyou'
        || !current_user_can('publish_posts') || !post_type_exists('pochipps') || !shortcode_exists('pochipp')
        || !defined('POCHIPP::META_SLUG') || constant('POCHIPP::META_SLUG')!=='pochipp_data'
        || !function_exists('POCHIPP\\get_searched_data_from_yahoo_api'))
        conoha_fail('pochipp_yahoo_register_unavailable');
    $query=$input['query']??''; $slug=$input['slug']??''; $title=$input['title']??'';
    $code=$input['yahoo_itemcode']??''; $expected=$input['expected_title']??'';
    $text_ok=static function($s,$n){return is_string($s)&&trim($s)!==''&&mb_strlen($s)<=$n
        && !preg_match('~[\\x00-\\x1f<>]|://~u',$s);};
    if (($input['approved']??false)!==true || !$text_ok($query,100) || !$text_ok($title,150)
        || !$text_ok($expected,300) || !preg_match('/^[a-z0-9]+(?:-[a-z0-9]+)*$/D',$slug)
        || !preg_match('/^[A-Za-z0-9_.:-]{1,160}$/D',$code)) conoha_fail('pochipp_yahoo_registration_schema');
    $norm=static function($s){return preg_replace('/[^a-z0-9]/','',strtolower($s));};
    $needle=$norm($query);
    if (strlen($needle)<6 || $norm($title)!==$needle || !str_contains($norm($expected),$needle)
        || preg_match('/中古|used|ジャンク|修理部品|ノブ|ケースのみ|アダプターのみ/iu',$expected))
        conoha_fail('pochipp_yahoo_product_identity');
    $allowed_image=static function($url){
        if (!is_string($url) || !pochipp_verify_https($url)) return false;
        $host=strtolower(wp_parse_url($url,PHP_URL_HOST)??'');
        return $host==='item-shopping.c.yimg.jp'||str_ends_with($host,'.yimg.jp')||str_ends_with($host,'.yahoo.co.jp');
    };
    $normalize_detail=static function($url){
        if (!is_string($url)||!pochipp_verify_https($url)) return '';
        $u=wp_parse_url($url);
        if (($u['host']??'')!=='store.shopping.yahoo.co.jp'
            || !preg_match('~^/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+\.html$~D',$u['path']??'')) return '';
        return 'https://store.shopping.yahoo.co.jp'.$u['path'];
    };
    $results=\POCHIPP\get_searched_data_from_yahoo_api($query);
    if (!is_array($results)||isset($results['error'])||count($results)>100) conoha_fail('pochipp_yahoo_native_search_failed');
    $matches=[];
    foreach ($results as $r) {
        if (!is_array($r)||($r['searched_at']??'')!=='yahoo'||($r['title']??'')!==$expected
            || ($r['yahoo_itemcode']??'')!==$code||!$allowed_image($r['image_url']??'')) continue;
        $url=$normalize_detail($r['yahoo_detail_url']??'');
        if ($url==='') continue;
        $r['yahoo_detail_url']=$url; $matches[]=$r;
    }
    if (count($matches)!==1) conoha_fail('pochipp_yahoo_candidate_changed');
    $candidate=$matches[0]; $detail=$candidate['yahoo_detail_url'];
    $type=get_post_type_object('pochipps');
    if (!current_user_can($type->cap->publish_posts)||!current_user_can($type->cap->create_posts))
        conoha_fail('pochipp_registration_permission');
    $ids=get_posts(['post_type'=>'pochipps','post_status'=>array_values(get_post_stati()),'fields'=>'ids',
      'numberposts'=>501,'suppress_filters'=>true]);
    if (count($ids)>500) conoha_fail('pochipp_duplicate_scan_limit');
    $owned=[];
    foreach ($ids as $id) {
        $post=get_post($id); if (!$post) conoha_fail('pochipp_duplicate_scan_post_missing');
        $data=json_decode((string)get_post_meta($id,'pochipp_data',true),true);
        $key=get_post_meta($id,'_mng_pochipp_key',true);
        if ($key===$slug) {
            if ($post->post_title!==$title||$post->post_name!==$slug
                ||($data['yahoo_itemcode']??'')!==$code||$normalize_detail($data['yahoo_detail_url']??'')!==$detail
                ||!in_array($post->post_status,['draft','publish'],true)) conoha_fail('pochipp_owned_conflict');
            $owned[]=(int)$id; continue;
        }
        if ($post->post_name===$slug||$post->post_name===$slug.'__trashed'
            || str_contains($norm($post->post_title),$needle)||($data['yahoo_itemcode']??'')===$code
            ||$normalize_detail($data['yahoo_detail_url']??'')===$detail) conoha_fail('pochipp_duplicate_candidate');
    }
    if (count($owned)>1) conoha_fail('pochipp_duplicate_owned');
    $id=$owned[0]??0;
    if (!$id) {
        $meta=array_intersect_key($candidate,array_flip(['keywords','searched_at','yahoo_itemcode','seller_id',
          'yahoo_detail_url','image_url','info','price','price_at','is_paypay']));
        $meta['keywords']=$query;
        $encoded=wp_json_encode($meta,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
        if (!$encoded) conoha_fail('pochipp_meta_encode');
        $id=wp_insert_post(wp_slash(['post_type'=>'pochipps','post_status'=>'draft','post_title'=>$title,
            'post_name'=>$slug,'post_content'=>'<!-- wp:pochipp/setting /-->',
            'meta_input'=>['pochipp_data'=>$encoded,'_mng_pochipp_key'=>$slug]]),true);
        if (is_wp_error($id)||!$id) conoha_fail('pochipp_draft_create_failed');
    }
    if (!current_user_can('edit_post',$id)) conoha_fail('pochipp_edit_permission');
    clean_post_cache($id); $post=get_post($id);
    if (!$post||$post->post_name!==$slug||$post->post_title!==$title) conoha_fail('pochipp_draft_identity');
    $refs=pochipp_verify_refs(do_shortcode('[pochipp id="'.(int)$id.'"]'));
    $img=array_values(array_filter($refs['images'],$allowed_image));
    $tracking=array_values(array_filter($refs['links'],static function($link)use($detail,$normalize_detail){
        if (pochipp_verify_affiliate_provider($link)!=='moshimo') return false;
        $u=wp_parse_url($link); parse_str($u['query']??'',$params);
        return $normalize_detail($params['url']??'')===$detail;
    }));
    if (!$img||!$tracking) conoha_fail('pochipp_yahoo_card_unverified_draft_retained');
    $image=wp_safe_remote_head($img[0],['timeout'=>10,'redirection'=>2]);
    if (is_wp_error($image)||wp_remote_retrieve_response_code($image)!==200
        || !str_starts_with((string)wp_remote_retrieve_header($image,'content-type'),'image/'))
        conoha_fail('pochipp_image_unverified_draft_retained');
    $was_draft=$post->post_status==='draft';
    if ($was_draft) {
        $published=wp_update_post(['ID'=>(int)$id,'post_status'=>'publish'],true);
        if (is_wp_error($published)||!$published) conoha_fail('pochipp_publish_failed');
    }
    clean_post_cache($id); $post=get_post($id);
    $endpoint='https://mynewgear.cyou/wp-json/wp/v2/pochipps/'.(int)$id;
    $response=wp_safe_remote_get($endpoint,['timeout'=>15,'redirection'=>0]);
    $rest=is_wp_error($response)?null:json_decode(wp_remote_retrieve_body($response),true);
    if (!$post||$post->post_status!=='publish'||is_wp_error($response)||wp_remote_retrieve_response_code($response)!==200
        ||($rest['id']??0)!==(int)$id||($rest['status']??'')!=='publish'||($rest['slug']??'')!==$slug) {
        if ($was_draft) wp_update_post(['ID'=>(int)$id,'post_status'=>'draft']);
        conoha_fail('pochipp_rest_unverified_draft_retained');
    }
    conoha_reply(['id'=>(int)$id,'status'=>'publish','image_count'=>count($img),'evidence'=>[
        'id'=>(int)$id,'slug'=>$slug,'title'=>$title,'image'=>true,'affiliate_verified'=>true,
        'provider'=>'yahoo_moshimo','rest'=>$endpoint]]);
    return;
}

 // Use Pochipp's own configured Rakuten search, never a guessed image, item code or tracking URL.
 if (in_array($mode,['pochipp_search','pochipp_register','pochipp_register_url'],true)) {
    $manual=$mode==='pochipp_register_url';
    if ($input['domain'] !== 'mynewgear.cyou' || wp_parse_url(home_url(), PHP_URL_HOST) !== 'mynewgear.cyou'
        || !current_user_can('publish_posts') || !post_type_exists('pochipps') || !shortcode_exists('pochipp')
        || (!$manual && !function_exists('POCHIPP\\get_searched_data_from_rakuten_api'))
        || !defined('POCHIPP::META_SLUG') || constant('POCHIPP::META_SLUG') !== 'pochipp_data')
        conoha_fail('pochipp_native_search_unavailable');
    $text_ok = static function($s,$n){return is_string($s) && trim($s)!=='' && mb_strlen($s)<=$n
        && !preg_match('~[\\x00-\\x1f<>]|://~u',$s);};
    $query=$input['query']??'';
    if (!$text_ok($query,100)) conoha_fail('pochipp_query');
    $candidates=[];
    $allowed_image=static function($url){
        $u=wp_parse_url($url); $host=strtolower($u['host']??'');
        return ($u['scheme']??'')==='https' && empty($u['user']) && empty($u['pass']) && empty($u['port'])
            && ($host==='image.rakuten.co.jp'||str_ends_with($host,'.rakuten.co.jp')||str_ends_with($host,'.rakuten.ne.jp'));
    };

    $manual_url='';
    if ($manual) {
        $manual_url=$input['product_url']??'';
        $model=$input['model']??'';
        if (($input['approved']??false)!==true || !$text_ok($model,50)
            || !preg_match('~^https://item\\.rakuten\\.co\\.jp/([A-Za-z0-9_-]+)/([A-Za-z0-9_.-]+)/$~D',$manual_url,$path))
            conoha_fail('pochipp_manual_url_invalid');
        $response=wp_safe_remote_get($manual_url,['timeout'=>20,'redirection'=>0,'limit_response_size'=>2000000]);
        if (is_wp_error($response)||wp_remote_retrieve_response_code($response)!==200)
            conoha_fail('pochipp_merchant_page_unavailable');
        $tags=new WP_HTML_Tag_Processor(wp_remote_retrieve_body($response));
        $meta=[];
        while ($tags->next_tag('META')) {
            $property=$tags->get_attribute('property');
            $content=$tags->get_attribute('content');
            if (is_string($property)&&is_string($content)&&in_array($property,['og:title','og:image','og:url'],true)&&!isset($meta[$property]))
                $meta[$property]=$content;
        }
        $normmodel=static function($s){return preg_replace('/[^a-z0-9]/','',strtolower($s));};
        $label=$meta['og:title']??'';
        $image=$meta['og:image']??'';
        $seller_path=wp_parse_url($image,PHP_URL_PATH);
        if (!$text_ok($label,300)||strlen($normmodel($model))<3
            || !preg_match('~(?<![A-Za-z0-9])'.preg_quote($model,'~').'(?![A-Za-z0-9])~i',$label)
            || preg_match('/中古|used|ジャンク/iu',$label)
            || !$allowed_image($image)||!is_string($seller_path)||!str_contains($seller_path,'/'.$path[1].'/')
            || (isset($meta['og:url'])&&rtrim(strtok($meta['og:url'],'?'),'/')!==rtrim($manual_url,'/')))
            conoha_fail('pochipp_merchant_metadata_unverified');
        $results=[['title'=>$label,'itemcode'=>$path[1].':'.$path[2],'searched_at'=>'rakuten',
            'rakuten_detail_url'=>$manual_url,'image_url'=>$image,'keywords'=>$query]];
    } else {
        $results=\POCHIPP\get_searched_data_from_rakuten_api($query);
        if (!is_array($results)||isset($results['error'])||count($results)>100)
            conoha_fail('pochipp_native_search_failed');
    }
    foreach ($results as $r) {
        if (!is_array($r) || !$text_ok($r['title']??'',300)
            || !preg_match('/^[A-Za-z0-9_-]+:[A-Za-z0-9_.-]+$/D',$r['itemcode']??'')
            || ($r['searched_at']??'')!=='rakuten' || !$allowed_image($r['image_url']??'')) continue;
        $u=wp_parse_url($r['rakuten_detail_url']??'');
        if (($u['scheme']??'')!=='https' || ($u['host']??'')!=='item.rakuten.co.jp'
            || !empty($u['user']) || !empty($u['pass']) || !empty($u['port'])) continue;
        $r['rakuten_detail_url']='https://item.rakuten.co.jp'.($u['path']??'');
        $candidates[]=$r;
    }
    if ($mode==='pochipp_search') {
        conoha_reply(['id'=>0,'status'=>'verified','image_count'=>0,'probe'=>[
          'query'=>$query,'candidates'=>array_map(static function($r){return [
             'title'=>$r['title'],'itemcode'=>$r['itemcode'],'image'=>true];},$candidates)]]);
        return;
    }
    $slug=$input['slug']??''; $title=$input['title']??''; $code=$input['itemcode']??'';
    $expected=$input['expected_title']??'';
    if ($manual) { $code=$results[0]['itemcode']; $expected=$results[0]['title']; }
    if (($input['approved']??false)!==true || !preg_match('/^[a-z0-9]+(?:-[a-z0-9]+)*$/D',$slug)
        || !$text_ok($title,150) || !$text_ok($expected,300)) conoha_fail('pochipp_registration_schema');
    $matches=array_values(array_filter($candidates,static function($r)use($code,$expected){
        return $r['itemcode']===$code && $r['title']===$expected;
    }));
    if (count($matches)!==1) conoha_fail('pochipp_candidate_changed');
    $candidate=$matches[0];
    $type=get_post_type_object('pochipps');
    if (!current_user_can($type->cap->publish_posts)||!current_user_can($type->cap->create_posts))
        conoha_fail('pochipp_registration_permission');
    $norm=static function($s){return preg_replace('/[^a-z0-9]/','',strtolower($s));};
    $ids=get_posts(['post_type'=>'pochipps','post_status'=>array_values(get_post_stati()),'fields'=>'ids',
      'numberposts'=>501,'suppress_filters'=>true]);
    if (count($ids)>500) conoha_fail('pochipp_duplicate_scan_limit');
    $owned=[];
    foreach ($ids as $id) {
        $post=get_post($id);
        $data=json_decode((string)get_post_meta($id,'pochipp_data',true),true);
        $key=get_post_meta($id,'_mng_pochipp_key',true);
        if ($key===$slug) {
            if ($post->post_title!==$title || $post->post_name!==$slug || ($manual ? ($data['rakuten_detail_url']??'')!==$manual_url : ($data['itemcode']??'')!==$code)
                || !in_array($post->post_status,['draft','publish'],true)) conoha_fail('pochipp_owned_conflict');
            $owned[]=(int)$id; continue;
        }
        if ($post->post_name===$slug || $post->post_name===$slug.'__trashed'
            || $norm($post->post_title)===$norm($title)
            || (strlen($norm($query))>=6 && str_contains($norm($post->post_title),$norm($query)))
            || ($data['itemcode']??'')===$code || ($manual && ($data['rakuten_detail_url']??'')===$manual_url)) conoha_fail('pochipp_duplicate_candidate');
    }
    if (count($owned)>1) conoha_fail('pochipp_duplicate_owned');
    $id=$owned[0]??0;
    if (!$id) {
        $meta=array_intersect_key($candidate,array_flip(['keywords','searched_at','itemcode','info',
            'image_url','rakuten_detail_url','price','price_at']));
        $meta['keywords']=$query;
        if ($manual) unset($meta['itemcode']); // No API item ID is claimed for manual cards.
        $encoded=wp_json_encode($meta,JSON_UNESCAPED_UNICODE|JSON_UNESCAPED_SLASHES);
        if (!$encoded) conoha_fail('pochipp_meta_encode');
        $id=wp_insert_post(wp_slash(['post_type'=>'pochipps','post_status'=>'draft',
            'post_title'=>$title,'post_name'=>$slug,'post_content'=>'<!-- wp:pochipp/setting /-->',
            'meta_input'=>['pochipp_data'=>$encoded,'_mng_pochipp_key'=>$slug]]),true);
        if (is_wp_error($id)||!$id) conoha_fail('pochipp_draft_create_failed');
    }
    if (!current_user_can('edit_post',$id)) conoha_fail('pochipp_edit_permission');
    clean_post_cache($id); $post=get_post($id);
    if (!$post || $post->post_name!==$slug || $post->post_title!==$title)
        conoha_fail('pochipp_draft_identity');
    // The existing production Pochipp shortcode must generate an image and a formal affiliate link.

    $refs=pochipp_verify_refs(do_shortcode('[pochipp id="'.(int)$id.'"]'));
    $img=array_values(array_filter($refs['images'],$allowed_image));
    $tracking=array_values(array_filter($refs['links'],static function($url){return pochipp_verify_affiliate_provider($url)==='moshimo' || pochipp_verify_affiliate_provider($url)==='rakuten';}));
    if ($manual) {
        $tracking=array_values(array_filter($tracking,static function($link)use($manual_url){
            $u=wp_parse_url($link); parse_str($u['query']??'', $params);
            return pochipp_verify_affiliate_provider($link)==='moshimo' && rtrim($params['url']??'','/')===rtrim($manual_url,'/');
        }));
    }
    if (!$img||!$tracking) conoha_fail('pochipp_card_unverified_draft_retained');
    $image=wp_safe_remote_head($img[0],['timeout'=>10,'redirection'=>2]);
    if (is_wp_error($image)||wp_remote_retrieve_response_code($image)!==200
        || !str_starts_with((string)wp_remote_retrieve_header($image,'content-type'),'image/'))
        conoha_fail('pochipp_image_unverified_draft_retained');
    $was_draft=$post->post_status==='draft';
    if ($was_draft) {
        $published=wp_update_post(['ID'=>(int)$id,'post_status'=>'publish'],true);
        if (is_wp_error($published)||!$published) conoha_fail('pochipp_publish_failed');
    }
    clean_post_cache($id); $post=get_post($id);
    $endpoint='https://mynewgear.cyou/wp-json/wp/v2/pochipps/'.(int)$id;
    $response=wp_safe_remote_get($endpoint,['timeout'=>15,'redirection'=>0]);
    $rest=is_wp_error($response)?null:json_decode(wp_remote_retrieve_body($response),true);
    if ($post->post_status!=='publish'||is_wp_error($response)||wp_remote_retrieve_response_code($response)!==200
        ||($rest['id']??0)!==(int)$id||($rest['status']??'')!=='publish'||($rest['slug']??'')!==$slug) {
        if ($was_draft) wp_update_post(['ID'=>(int)$id,'post_status'=>'draft']);
        conoha_fail('pochipp_rest_unverified_draft_retained');
    }
    conoha_reply(['id'=>(int)$id,'status'=>'publish','image_count'=>count($img),'evidence'=>[
        'id'=>(int)$id,'slug'=>$slug,'title'=>$title,'image'=>true,
        'affiliate_verified'=>true,'rest'=>'https://mynewgear.cyou/wp-json/wp/v2/pochipps/'.(int)$id]]);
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
// Owner-requested area template gate, only before creating a new public area post.
// Existing public articles remain available while corrected. Other sites are unchanged.
function conoha_require_area_template($post) {
    if (wp_parse_url(home_url(), PHP_URL_HOST) !== 'trunkroom-navi.click'
        || !preg_match('/駅(?:周辺|近く).*トランクルーム/u', $post->post_title)) return;
    if (!conoha_area_post($post->post_title)) conoha_fail('area_template_title');
    $body = $post->post_content;
    foreach ([1804,285,294,293,292] as $block) {
        if (!preg_match('/<!--\s*wp:sgb\/content-block\s+\{[^}]*"contentBlockId"\s*:\s*' . $block . '(?![0-9])[^}]*\}\s*\/-->/u', $body))
            conoha_fail('area_template_shared_block');
    }
    foreach (['この記事で紹介しているエリア','おすすめトランクルーム','まとめ'] as $heading) {
        if (!str_contains($body, $heading)) conoha_fail('area_template_structure');
    }
    if (!str_contains($body, 'topread.png') || !preg_match('~(?:px\.a8\.net|moshimo\.com)~', $body)
        || str_contains($body, 'asset://') || str_contains($body, 'image-slot:'))
        conoha_fail('area_template_structure');
    $featured = (int)get_post_thumbnail_id($post->ID);
    if (!$featured || !is_file((string)get_attached_file($featured))) conoha_fail('area_template_featured');
    $tags = new WP_HTML_Tag_Processor($body);
    $images = [];
    while ($tags->next_tag('IMG')) {
        $url = (string)$tags->get_attribute('src');
        if (wp_parse_url($url, PHP_URL_HOST) !== 'trunkroom-navi.click'
            || !preg_match('~/(?:conoha-|mng-editorial-)[a-f0-9]{64}[^/]*\.webp$~iD', $url)) continue;
        $id = (int)attachment_url_to_postid($url);
        if ($id && $id !== $featured && is_file((string)get_attached_file($id))) $images[$id] = true;
    }
    if (count($images) < 4) conoha_fail('area_template_required_images');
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
        // Issue #11: owner-approved non-station comparison, pinned to the original package and post.
        // The exact editorial journal, cover, permissions and final snapshot checks below remain mandatory.
        || !(conoha_area_post($post->post_title) || (
            (int) $post->ID === 2841
            && $post->post_name === 'campaign-comparison'
            && ($input['expected_slug'] ?? null) === 'campaign-comparison'
            && ($input['sha'] ?? null) === '5e100a09b6df2596c19f0fc14bc56a464a0a62d2d0a903c68457fb0cda61d34d'
        ))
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
        conoha_require_area_template($post);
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

