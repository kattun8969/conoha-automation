<?php
// Offline regression: php tests/reviewed_campaign_snapshot.php CASE
// Executes the actual wordpress_job.php reviewed_snapshot entry point with minimal WP stubs.
$case = $argv[1] ?? '';
$allowed = ['campaign','station','wrong_id','wrong_slug','wrong_sha','wrong_title',
    'wrong_body','wrong_cover','no_cover','no_permission','wrong_site','unresolved_asset','other_non_station'];
if (!in_array($case,$allowed,true)) exit(2);
$sha='5e100a09b6df2596c19f0fc14bc56a464a0a62d2d0a903c68457fb0cda61d34d';
$domain=$case==='wrong_site'?'mynewgear.cyou':'trunkroom-navi.click';
$post=(object)[
  'ID'=>2841,'post_type'=>'post','post_status'=>'draft','post_name'=>'campaign-comparison',
  'post_title'=>'トランクルームのキャンペーン比較','post_content'=>'<p>Verified body</p>',
];
if ($case==='station') {
    $post->ID=2786;
    $post->post_name='iogi';
    $post->post_title='井荻駅周辺で安いトランクルームはどこ？料金比較＆おすすめ3選';
}
if ($case==='wrong_id') $post->ID=2842;
if ($case==='wrong_slug') $post->post_name='different';
if ($case==='other_non_station') { $post->ID=3000; $post->post_name='other'; }
if ($case==='unresolved_asset') $post->post_content.='asset://bad';
$featured=$case==='no_cover'?0:2840;
$input=[
  'id'=>$post->ID,'domain'=>$domain,'sha'=>$case==='wrong_sha'?str_repeat('a',64):$sha,
  'expected_slug'=>$post->post_name,
  'reviewed'=>['post_name'=>$post->post_name,'post_title'=>$post->post_title,
    'post_content'=>$post->post_content,'featured'=>$featured],
];
if ($case==='wrong_title') $input['reviewed']['post_title']='stale';
if ($case==='wrong_body') $input['reviewed']['post_content']='stale';
if ($case==='wrong_cover') $input['reviewed']['featured']=9999;
class WP_CLI {
  static function error($code) { throw new RuntimeException($code); }
  static function line($line) { echo $line, PHP_EOL; }
}
function get_option($key) { global $domain; return 'https://'.$domain; }
function home_url() { global $domain; return 'https://'.$domain; }
function wp_parse_url($url,$field=-1) { return parse_url($url,$field); }
function current_user_can($cap,...$rest) { global $case; return !($case==='no_permission' && $cap==='publish_posts'); }
function get_post($id) { global $post; return $id===$post->ID?$post:null; }
function get_post_meta($id,$key,$single) { global $sha; return $sha; }
function get_post_thumbnail_id($id) { global $featured; return $featured; }
function get_attached_file($id) { return __FILE__; }
function wp_json_encode($data) { return json_encode($data); }
$tmp=tempnam(sys_get_temp_dir(),'reviewed-campaign');
file_put_contents($tmp,json_encode($input));
$args=['reviewed_snapshot',$tmp];
$shouldPass=in_array($case,['campaign','station'],true);
try {
  include dirname(__DIR__).'/wordpress_job.php';
  if (!$shouldPass) { fwrite(STDERR,"unexpected PASS: ".$case.PHP_EOL); exit(1); }
} catch (RuntimeException $e) {
  if ($shouldPass || !in_array($e->getMessage(),['reviewed_draft_changed','reviewed_publish_permission'],true)) {
      fwrite(STDERR,$e->getMessage().PHP_EOL); exit(1);
  }
} finally { unlink($tmp); }
echo "PASS: ".$case.PHP_EOL;
