<?php
// Offline contract fixture; invokes the actual WP-CLI entry point with lightweight WP shims.
// Run php tests/pochipp_diagnose_fixture.php {native_failure|empty|no_hook|secret_error|wrong_site|bad_merchant} [wordpress_job.php]
namespace POCHIPP {
    function get_searched_data_from_rakuten_api($query) {
        if($query!=='BOSS GE-7') throw new \RuntimeException('unexpected query');
        ++$GLOBALS['native_calls'];
        if($GLOBALS['scenario']==='no_hook') return ['error'=>'CANARY_BODY_CREDENTIAL'];
        if($GLOBALS['scenario']==='empty') return [];
        $body = $GLOBALS['scenario']==='secret_error' ? '{"error":"CANARY_BODY_CREDENTIAL"}' : '{"error":"wrong_parameter","error_description":"CANARY_BODY_CREDENTIAL"}';
        $response=['code'=>400,'body'=>$body];
        ($GLOBALS['debug_hook'])($response,'response','WP_Http',[],
           'https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20220601?applicationId=CANARY_APP&accessKey=CANARY_KEY');
        return ['error'=>'CANARY_BODY_CREDENTIAL'];
    }
}
namespace {
    $GLOBALS['scenario']=$argv[1]??'native_failure';
    $GLOBALS['native_calls']=0; $GLOBALS['merchant_calls']=0; $GLOBALS['debug_hook']=null;
    $GLOBALS['lines']=[];
    define('WP_PLUGIN_DIR','/unused');
    class WP_CLI {
        static function error($code){throw new RuntimeException($code);}
        static function line($line){$GLOBALS['lines'][]=$line;}
    }
    function get_option($k){return 'https://mynewgear.cyou';}
    function home_url(){return 'https://mynewgear.cyou';}
    function wp_parse_url($url,$field=-1){return parse_url($url,$field);}
    function current_user_can(...$x){return true;}
    function post_type_exists($x){return $x==='pochipps';}
    function shortcode_exists($x){return $x==='pochipp';}
    function get_file_data($f,$keys){return ['version'=>'1.19.0'];}
    function wp_json_encode($x){return json_encode($x);}
    function is_wp_error($x){return false;}
    function wp_remote_retrieve_response_code($x){return $x['code'];}
    function wp_remote_retrieve_body($x){return $x['body'];}
    function add_action($name,$callback,...$args){if($name!=='http_api_debug')throw new RuntimeException('hook');$GLOBALS['debug_hook']=$callback;}
    function remove_action($name,$callback,...$args){if($GLOBALS['debug_hook']!==$callback)throw new RuntimeException('hook mismatch');$GLOBALS['debug_hook']=null;}
    if(!function_exists('mb_strlen')){function mb_strlen($x){return strlen($x);}}
    // No write API may be invoked. A write attempt is a hard test failure.
    function wp_insert_post(...$x){throw new RuntimeException('unexpected write');}
    function wp_update_post(...$x){throw new RuntimeException('unexpected write');}
    function update_option(...$x){throw new RuntimeException('unexpected write');}
    function update_post_meta(...$x){throw new RuntimeException('unexpected write');}
    function wp_safe_remote_get($url,$options) {
        ++$GLOBALS['merchant_calls'];
        if($url!=='https://item.rakuten.co.jp/ikeshibu/141955/'||$options['redirection']!==0)
            throw new RuntimeException('unexpected outbound url');
        return ['code'=>200,'body'=>'fixture'];
    }
    class WP_HTML_Tag_Processor {
        private $idx=-1; private $data=[];
        function __construct($body) {
            $bad=$GLOBALS['scenario']==='bad_merchant';
            $this->data=[
             ['property'=>'og:title','content'=>$bad?'BOSS GE-70 中古 CANARY_MERCHANT':'BOSS GE-7 CANARY_MERCHANT'],
             ['property'=>'og:image','content'=>$bad?'https://evil.invalid/CANARY_IMAGE':'https://image.rakuten.co.jp/ikeshibu/CANARY_IMAGE.jpg'],
             ['property'=>'og:url','content'=>$bad?'https://item.rakuten.co.jp/ikeshibu/wrong/':'https://item.rakuten.co.jp/ikeshibu/141955/']];
        }
        function next_tag($name){return ++$this->idx<count($this->data);}
        function get_attribute($a){return $this->data[$this->idx][$a]??null;}
    }
    function check($ok,$msg){if(!$ok)throw new RuntimeException($msg);}
    $args=['pochipp_diagnose','data://text/plain,'.rawurlencode(json_encode(['domain'=>$GLOBALS['scenario']==='wrong_site'?'trunkroom-navi.click':'mynewgear.cyou']))];
    try {require $argv[2]??__DIR__.'/../wordpress_job.php';}
    catch(RuntimeException $e){
        if($GLOBALS['scenario']!=='wrong_site'||$e->getMessage()!=='site_mismatch')throw $e;
        check($GLOBALS['native_calls']===0&&$GLOBALS['merchant_calls']===0,'cross-site side effects');
        echo "PASS wrong_site\n"; exit;
    }
    check(count($GLOBALS['lines'])===1,'duplicate or missing receipt');
    $line=$GLOBALS['lines'][0];
    check(!str_contains($line,'CANARY_')&&!str_contains($line,'https://'),'credential, raw metadata, URL leakage');
    check(str_starts_with($line,'CONOHA: '),'receipt prefix');
    $out=json_decode(substr($line,8),true);
    check($out['id']===0&&$out['status']==='verified'&&$out['image_count']===0,'not read-only receipt');
    $probe=$out['probe']; check($probe['kind']==='diagnostic_not_registration','diagnostic mistaken for registration');
    check($probe['plugin_version']==='1.19.0','version');
    check($probe['release_marker']==='pochipp_ge7_diagnostic_v1_20261225','release marker');
    check($GLOBALS['native_calls']===1&&$GLOBALS['merchant_calls']===1&&$GLOBALS['debug_hook']===null,'call limits or hook cleanup');
    if(in_array($GLOBALS['scenario'],['no_hook','empty'],true)){
        check($probe['native']['http_observed']===false&&$probe['native']['requests']===[],'absence must remain unknown');
        check($probe['native']['outcome']===($GLOBALS['scenario']==='empty'?'empty':'failed'),'native classification');
    }else{
        check($probe['native']['outcome']==='failed','native error');
        $req=$probe['native']['requests'][0];
        check($req['application_id_sent']&&$req['access_key_sent']&&$req['http_code']===400&&$req['api_version']==='20220601','HTTP diagnostic');
        check($req['error_class']===($GLOBALS['scenario']==='secret_error'?'other':'wrong_parameter'),'upstream code allowlist');
    }
    $m=$probe['merchant']; check($m['http_code']===200&&$m['source_metadata_only']===true,'merchant check');
    $bad=$GLOBALS['scenario']==='bad_merchant';
    foreach(['exact_model','condition_allowed','image_origin_allowed','seller_path_match','canonical_match_or_absent'] as $field)
        check($m[$field]===!$bad,'merchant predicate '.$field);
    echo 'PASS '.$GLOBALS['scenario']."\n";
}
