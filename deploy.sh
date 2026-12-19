#!/bin/sh
# Deploy (or update) one film's site: copies the page, the script and the
# film's config, then refreshes its data once. data.json is never overwritten.
#   ./deploy.sh films/dune3.json user@server:/var/www/html/dune3boxoffice
set -eu
[ $# -eq 2 ] || { echo "usage: $0 films/<film>.json <host>:<folder>" >&2; exit 2; }
config=$1 target=$2
host=${target%%:*} dir=${target#*:}
[ -f "$config" ] || { echo "no such config: $config" >&2; exit 2; }
python3 -c 'import json,sys; json.load(open(sys.argv[1]))' "$config"
here=$(dirname "$0")
ssh "$host" "mkdir -p '$dir'"
rsync -a "$here/index.html" "$here/update.py" "$target/"
rsync -a "$config" "$target/config.json"
ssh "$host" "cd '$dir' && python3 -B update.py"
