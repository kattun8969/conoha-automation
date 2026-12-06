<?php
// Isolated regression: no WordPress bootstrapping or production access.
class WP_CLI {
    public static function error($message) { throw new RuntimeException($message); }
    public static function line($message) { throw new RuntimeException('unexpected_output'); }
}
function expect_hold($callback) {
    try {
        $callback();
    } catch (RuntimeException $error) {
        if ($error->getMessage() === 'governance_migration_hold') return;
        throw $error;
    }
    throw new RuntimeException('hold_not_enforced');
}
if (isset($argv[1])) {
    $verb = $argv[1];
    expect_hold(static function () use ($verb) {
        $args = [$verb, '/nonexistent-migration-hold-input'];
        require __DIR__ . '/wordpress_job.php';
    });
    exit(0);
}
foreach (['draft', 'publish', 'restore', 'edit', 'unknown', ''] as $verb) {
    // Each include gets a new PHP process to avoid redeclaring helper functions.
    passthru(escapeshellarg(PHP_BINARY) . ' ' . escapeshellarg(__FILE__) . ' ' . escapeshellarg($verb), $status);
    if ($status !== 0) throw new RuntimeException('hold_child_failed');
}
define('WP_CLI', true);
expect_hold(static function () {
    require __DIR__ . '/mynewgear-editorial/mynewgear_editorial.php';
});
expect_hold(static function () {
    mng_job(['operation' => 'execute']);
});
echo "Migration hold PHP checks passed.\n";
