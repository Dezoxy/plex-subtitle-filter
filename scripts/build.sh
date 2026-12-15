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
version=$(cut -f1 runtime/compat.tsv)
digest=$(cut -f2 runtime/compat.tsv)
if [ "${#digest}" -ne 71 ] || ! printf '%s\n' "$digest" | grep -Eq '^sha256:[0-9a-f]{64}$'; then
    printf '%s\n' 'Expected one Plex image digest in runtime/compat.tsv' >&2
    exit 1
fi

mkdir -p build
staging=$(mktemp -d "$root/build/staging.XXXXXX")
cleanup() {
    rm -f -- "$staging/start" "$staging/scanner" "$staging/filter.so" \
        "$staging/compat.tsv" "$staging/SHA256SUMS"
    rmdir -- "$staging"
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM

docker_local run --rm --pull never --network none --platform linux/amd64 \
    --entrypoint /bin/sh -i "$repository@$digest" -se -- "$digest" "$version" \
    > "$staging/compat.tsv" <<'PROBE'
cd /usr/lib/plexmediaserver
package=$(dpkg-query -W -f='${db:Status-Status} ${Version}' plexmediaserver)
if [ "$package" != "installed $2" ]; then
    printf 'Unexpected Plex package: %s\n' "$package" >&2
    exit 1
fi
test ! -e 'Plex Media Scanner.original'
server=$(sha256sum 'Plex Media Server')
scanner=$(sha256sum 'Plex Media Scanner')
format=$(sha256sum lib/libavformat.so.60)
printf '%s\t%s\t%s\t%s\t%s\n' "${package#installed }" "$1" "${server%% *}" "${scanner%% *}" "${format%% *}"
PROBE
if ! cmp -s runtime/compat.tsv "$staging/compat.tsv"; then
    printf '%s\n' 'The cached Plex image does not match runtime/compat.tsv' >&2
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
