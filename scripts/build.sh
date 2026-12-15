#!/bin/sh
set -eu
umask 022

root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd)
cd "$root"

context=${PSF_DOCKER_CONTEXT:-$(docker context show)}
endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}' "$context")
case "$endpoint" in
    unix:///*) ;;
    *) printf 'Expected a local Docker Unix socket, got %s\n' "$endpoint" >&2; exit 1 ;;
esac
docker_local() {
    docker --context "$context" "$@"
}

if [ "$#" -ne 0 ]; then
    printf 'Usage: %s\n' "$0" >&2
    exit 64
fi

builder=plex-subtitle-filter-builder:local
repository=lscr.io/linuxserver/plex
older_digest=sha256:e9a7eb6f771e25099d09a6f8fbdbcc6fe0a1366287236685f3256c2e9304d73f
newer_digest=sha256:cccb24c602dffb1b157d6170827bfde7947823e9dffcb4e3a13736edc373c8a8
newer_image="$repository@$newer_digest"

compatibility_row() {
    docker_local run --rm --pull never --network none --platform linux/amd64 \
        --entrypoint /bin/sh -i "$1" -se -- "$2" "$3" <<'PROBE'
cd /usr/lib/plexmediaserver
version=$(dpkg-query -W -f='${db:Status-Status} ${Version}' plexmediaserver)
case "$version" in
    "installed $2".*) version=${version#installed } ;;
    *) printf 'Unexpected Plex package: %s\n' "$version" >&2; exit 1 ;;
esac
test ! -e 'Plex Media Scanner.original'
server=$(sha256sum 'Plex Media Server')
scanner=$(sha256sum 'Plex Media Scanner')
format=$(sha256sum lib/libavformat.so.60)
printf '%s\t%s\t%s\t%s\t%s\n' "$version" "$1" "${server%% *}" "${scanner%% *}" "${format%% *}"
PROBE
}

mkdir -p build
staging=$(mktemp -d "$root/build/staging.XXXXXX")
cleanup() {
    rm -f -- "$staging/start" "$staging/scanner" "$staging/filter.so" \
        "$staging/compat.tsv" "$staging/SHA256SUMS"
    rmdir -- "$staging"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

compatibility_row "$repository@$older_digest" "$older_digest" 1.43.5 > "$staging/compat.tsv"
compatibility_row "$newer_image" "$newer_digest" 1.43.6 >> "$staging/compat.tsv"
if ! cmp -s runtime/compat.tsv "$staging/compat.tsv"; then
    printf '%s\n' 'The cached Plex images do not match runtime/compat.tsv' >&2
    exit 1
fi
install -m 755 runtime/start runtime/scanner "$staging"
docker_local build --builder "$context" --platform linux/amd64 --file scripts/builder.Dockerfile --tag "$builder" .
uid=$(id -u)
gid=$(id -g)
docker_local run --rm --pull never --network none --platform linux/amd64 \
    --user "$uid:$gid" --cap-drop ALL --security-opt no-new-privileges \
    --tmpfs "/usr/lib/plexmediaserver:uid=$uid,gid=$gid,mode=0700,exec" \
    --tmpfs "/media:uid=$uid,gid=$gid,mode=0700" \
    --mount "type=bind,src=$root/src,dst=/work/src,readonly" \
    --mount "type=bind,src=$root/tests/unit,dst=/work/tests/unit,readonly" \
    --mount "type=bind,src=$staging,dst=/output" \
    "$builder" /bin/sh -ec '
        # Plex supplies musl and libavformat at runtime. Link neither glibc
        # nor Ubuntu FFmpeg, and avoid compiler-injected glibc symbols.
        gcc -O2 -Wall -Wextra -Werror -fPIC -shared -fno-stack-protector \
            -nostdlib -U_FORTIFY_SOURCE -D_FORTIFY_SOURCE=0 \
            -o /output/filter.so /work/src/filter.c
        readelf -d /output/filter.so > /tmp/psf-dynamic
        if grep -Fq "(NEEDED)" /tmp/psf-dynamic; then
            printf "%s\n" "Filter must not require any additional shared libraries" >&2
            exit 1
        fi
        PSF_TEST_BUILDER=1 sh /work/tests/unit/filter.sh /output/filter.so
        cd /output
        sha256sum start scanner filter.so compat.tsv > SHA256SUMS
        printf "Bundle manifest SHA256: "
        sha256sum SHA256SUMS
    '

destination="$root/build/bundle"
mkdir -p "$destination"
chmod 755 "$destination"
for file in start scanner filter.so compat.tsv SHA256SUMS; do
    mv -f -- "$staging/$file" "$destination/$file"
done
printf 'Bundle: %s\n' "$destination"
