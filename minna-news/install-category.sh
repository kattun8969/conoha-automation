#!/usr/bin/env bash
set -euo pipefail
umask 022
root="$HOME/public_html/kajiplus.info"
wp=(php "$HOME/automation-common/bin/wp-cli.phar" "--path=$root")
src="$(cd "$(dirname "$0")" && pwd)/minna-news-category.php"
[[ -f "$root/wp-config.php" && -f "$src" ]]
[[ "$("${wp[@]}" option get home)" =~ ^https://kajiplus\.info/?$ ]]
php -l "$src"
dir="$root/wp-content/mu-plugins"
mkdir -p "$dir"
[[ ! -L "$dir" && ! -L "$dir/minna-news-category.php" ]]
tmp="$(mktemp "$dir/.minna-news.XXXXXX")"
trap 'rm -f "$tmp"' EXIT
install -m 0644 "$src" "$tmp"
mv -f "$tmp" "$dir/minna-news-category.php"
echo "minna_news_category_installed"
