<?php
// Offline fixture only: real editor functions, stubbed WordPress calls and HTTP.
// Not a substitute for an authenticated WP snapshot or public mobile check.
require __DIR__.'/mynewgear_editorial.php';
class WP_HTML_Tag_Processor {
    private array $tokens=[]; private int $index=-1;
    public function __construct(string $html) {
        $html=preg_replace('~<!--.*?-->~s','',$html);
        preg_match_all('~<([a-z][a-z0-9-]*)(?:\s[^<>]*)?>~i',$html,$matches,PREG_SET_ORDER);
        foreach ($matches as $m) {
            preg_match_all('~([a-zA-Z0-9_:-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')~',$m[0],$attrs,PREG_SET_ORDER);
            $map=[]; foreach ($attrs as $a) $map[strtolower($a[1])]=html_entity_decode($a[3]!==''?$a[3]:($a[4]??''), ENT_QUOTES);
            $this->tokens[]=[strtoupper($m[1]),$map];
        }
    }
    public function next_tag($filter=null) { while (++$this->index<count($this->tokens)) {if ($filter===null || $this->tokens[$this->index][0]===strtoupper($filter)) return true;} return false; }
    public function get_tag() {return $this->tokens[$this->index][0];}
    public function get_attribute($name) {return $this->tokens[$this->index][1][strtolower($name)]??null;}
}
class FakePost {
    public function __construct(public int $ID,public string $post_type,public string $post_name,public string $post_status='publish',public string $post_content='',public string $post_title='Fixture') {}
    public function to_array(){return get_object_vars($this);}
}
function get_post($id){return $GLOBALS['posts'][$id]??null;}
function get_permalink($post){$p=is_int($post)?get_post($post):$post;return $p->ID===12?home_url('/'):home_url(($p->post_type==='minna_machine'?'/slot-machines/':'/').$p->post_name.'/');}
function home_url($path=''){return 'https://kajiplus.info'.$path;}
function wp_parse_url($url,$component=-1){return parse_url($url,$component);}
function clean_post_cache($id){}
function get_option($key){return ['show_on_front'=>'page','page_on_front'=>12][$key]??null;}
function get_post_thumbnail_id($id){return 0;}
function wp_safe_remote_get($url,$opts){$GLOBALS['http_calls'][]=$url;return ['code'=>200,'body'=>array_shift($GLOBALS['responses'])??''];}
function wp_remote_retrieve_response_code($r){return $r['code'];}
function wp_remote_retrieve_body($r){return $r['body'];}
function is_wp_error($r){return false;}
function add_query_arg($k,$v,$u){return $u.'?'.$k.'='.$v;}
$fakewp=sys_get_temp_dir().'/mng-top12-fake-wp-'.bin2hex(random_bytes(6)).'/';
@mkdir($fakewp.'wp-admin/includes',0777,true);file_put_contents($fakewp.'wp-admin/includes/post.php','<?php // fixture only');
define('ABSPATH',$fakewp);
function check($ok,$name){if(!$ok)throw new RuntimeException('FAIL '.$name);echo "PASS ".$name."\n";}
function reject($callback,$expected,$name){try{$callback();}catch(RuntimeException $e){check($e->getMessage()===$expected,$name.' ['.$e->getMessage().']');return;}throw new RuntimeException('FAIL '.$name.' unexpected success');}
$panel='<section class="mh-panel mh-catalog" id="mh-new"><h2>今月の新台</h2><div class="mh-grid">';
foreach(minna_new_panel_legacy_paths() as $i=>$path){
 $panel.='<article class="mh-card" data-search="keep-'.$i.'"><a class="mh-card-main" href="'.$path.'"><img src="https://example.test/image-'.$i.'.webp" alt=""><strong>keep-'.$i.'</strong></a><small>導入予定 12月'.($i===4?'21':'7').'日</small></article>';
}
$panel.='</div></section>';
$prefix='<!-- wp:html --><section id="search"><a href="/keep/">Keep</a><img src="https://example.test/keep.webp"></section>';
$suffix='<style>#mh-new .mh-card small{display:none!important}#mh-news{display:none!important}</style><section id="mh-news">News</section><!-- /wp:html -->';
$before=['post_title'=>'Fixture','post_name'=>'front-page','post_content'=>$prefix.$panel.$suffix,'post_status'=>'publish','featured'=>0,'url'=>home_url('/')];
$GLOBALS['posts']=[12=>new FakePost(12,'page','front-page','publish',$before['post_content']),477=>new FakePost(477,'post','blue-reflection'),499=>new FakePost(499,'post','majo-to-yajuu')];
$req=['site'=>'minna','job'=>['id'=>'edit-minna-home-new-cards-20261224-1927','action'=>'rewrite_top','slug'=>'minna-home','post_id'=>12,'section'=>'mh-new','approved'=>true,'post_type'=>'page'],'body'=>'<section id="mh-new">MINNA_NEW_CARDS_20261224</section>','master'=>['products'=>[]],'asset_files'=>[],'job_sha'=>str_repeat('a',64)];
$GLOBALS['mng_request']=$req;
$result=mng_plan($req,$before,false);$after=$result['after'];$proof=$result['proof'];$html=$after['post_content'];
check($proof['minna_new_panel'] && minna_new_panel_verified($html),'actual_planner_routes_and_replaces');
check(substr_count($html,'id="mh-new"')===1 && substr_count($html,'<!-- mng-editorial:mh-new:start -->')===1,'unique_section_markers');
check(str_contains($html,$prefix) && str_contains($html,str_replace('#mh-new .mh-card small{display:none!important}','',$suffix)),'outside_and_other_css_preserved');
check(count(array_diff(mng_refs($before['post_content'])['links'], mng_refs($html)['links']))===0 && count(array_diff(mng_refs($before['post_content'])['images'],mng_refs($html)['images']))===0,'legacy_refs_preserved');
for($i=0;$i<5;$i++)check(substr_count($html,'data-search="keep-'.$i.'"')===1,'legacy_alias_'.$i.'_preserved');
check($before['post_content']===$GLOBALS['posts'][12]->post_content,'dry_plan_does_not_write');
$wrong=$req;$wrong['body']='<section id="mh-new">UNAPPROVED</section>';
reject(fn()=>mng_plan($wrong,$before,false),'existing_section_conflict','wrong_marker_generic_guard');
$wrong=$req;$wrong['job']['approved']=false;
reject(fn()=>mng_plan($wrong,$before,false),'existing_section_conflict','wrong_approval_generic_guard');
$GLOBALS['posts'][477]->post_type='minna_machine';
reject(fn()=>mng_plan($req,$before,false),'minna_new_panel_target_changed','migration_conflict_guard');
$GLOBALS['posts'][477]->post_type='post';
$bad=$before;$bad['post_content'].=$panel;
reject(fn()=>mng_plan($req,$bad,false),'minna_new_panel_missing_or_ambiguous','duplicate_id_rejected');
$bad=$before;$bad['post_content']=str_replace('導入予定 12月7日','異なる日付',$bad['post_content']);
reject(fn()=>mng_plan($req,$bad,false),'minna_new_panel_date_conflict','changed_dates_rejected');
$bad=$before;$bad['post_content']=str_replace('class="mh-panel mh-catalog" id="mh-new"','id="mh-new" class="mh-panel mh-catalog"',$bad['post_content']);
reject(fn()=>mng_plan($req,$bad,false),'minna_new_panel_missing_or_ambiguous','legacy_attribute_order_rejected');
$GLOBALS['posts'][12]->post_content=$html;
$GLOBALS['responses']=[$html];$GLOBALS['http_calls']=[];
check(mng_public(12,$after,$proof)===home_url('/') && count($GLOBALS['http_calls'])===1,'actual_public_readback_pass');
$GLOBALS['responses']=[$before['post_content'],$html];$GLOBALS['http_calls']=[];
check(mng_public(12,$after,$proof)===home_url('/') && count($GLOBALS['http_calls'])===2,'stale_cache_fresh_readback_pass');
$badHtml=str_replace('href="/majo-to-yajuu/"','href="/other/"',$html);$GLOBALS['responses']=[$badHtml,$badHtml];$GLOBALS['http_calls']=[];
reject(fn()=>mng_public(12,$after,$proof),'public_body_image_or_links_unverified','public_missing_target_rejected');
$badHtml=str_replace($proof['marker'],'wrong-marker',$html);$GLOBALS['responses']=[$badHtml,$badHtml];
reject(fn()=>mng_public(12,$after,$proof),'public_body_image_or_links_unverified','public_missing_marker_rejected');
$badHtml=$html.'<style>#mh-new .mh-card small{display:none!important}</style>';$GLOBALS['responses']=[$badHtml,$badHtml];
reject(fn()=>mng_public(12,$after,$proof),'public_body_image_or_links_unverified','public_hidden_labels_rejected');
$badHtml=str_replace('class="mh-panel mh-catalog" id="mh-new"','id="mh-new" class="mh-panel mh-catalog"',$html);$GLOBALS['responses']=[$badHtml,$badHtml];
reject(fn()=>mng_public(12,$after,$proof),'public_body_image_or_links_unverified','public_attribute_reorder_rejected');
$GLOBALS['posts'][12]->post_content.='changed';
reject(fn()=>mng_public(12,$after,$proof),'wordpress_readback_mismatch','concurrent_snapshot_rejected');
@unlink($fakewp."wp-admin/includes/post.php"); @rmdir($fakewp."wp-admin/includes"); @rmdir($fakewp."wp-admin"); @rmdir($fakewp);
echo "ALL 23 FIXTURE CHECKS PASSED\n";
