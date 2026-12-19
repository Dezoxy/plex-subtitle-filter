#!/bin/sh
set -eu
ulimit -c 0

plex=/usr/lib/plexmediaserver
if [ "${PSF_TEST_BUILDER:-}" != 1 ] || [ ! -f /.dockerenv ] ||
    [ ! -f /work/tests/unit/filter.c ] || [ -L "$plex" ] ||
    { [ -d "$plex" ] && [ -n "$(ls -A "$plex")" ]; } ||
    [ -L /media ] || { [ -d /media ] && [ -n "$(ls -A /media)" ]; }; then
    printf '%s\n' 'Refusing to create fixtures outside an empty test builder container' >&2
    exit 1
fi

scratch=$(mktemp -d)
scanner="$plex/Plex Media Scanner.original"
other="$plex/Other Scanner"
filter=${1:?pass the built filter path}
matroska=matroska,webm
mp4=mov,mp4,m4a,3gp,3g2,mj2
unset PSF_ROOT_PAIRS PSF_DEBUG

mkdir -p "$plex" /media
gcc -Wall -Wextra -Werror -fPIC -shared -o "$scratch/libtest_passthrough.so" /work/tests/unit/passthrough.c
gcc -Wall -Wextra -Werror -rdynamic -o "$scanner" /work/tests/unit/filter.c \
    -L"$scratch" -ltest_passthrough -Wl,-rpath,"$scratch"
cp "$scanner" "$other"
cp "$scanner" "$scratch/Plex Media Scanner.original"

touch /media/test.mkv /media/test.WEBM /media/test.mp4 /media/test.mov \
    /media/test.srt "$scratch/outside.mkv"
ln -s "$scratch/outside.mkv" /media/outside.mkv
ln -s /media/test.mkv "$scratch/inside.mkv"
ln -s /media/test.srt /media/mislabeled.mkv
mkdir /media/directory.mkv

run() {
    executable=$1
    shift
    if ! LD_PRELOAD="$filter" "$executable" "$@" >"$scratch/counts" 2>"$scratch/stderr"; then
        cat "$scratch/stderr" >&2
        exit 1
    fi

    expected=${diagnostic:-}
    if [ "$4" = 1 ]; then
        expected='embedded_subtitles_hidden=2'
    fi
    if [ -n "$expected" ]; then
        expected="plex-subtitle-filter $expected"
    fi
    if [ "$(cat "$scratch/stderr")" != "$expected" ]; then
        printf 'Expected stderr "%s", got:\n' "$expected" >&2
        cat "$scratch/stderr" >&2
        exit 1
    fi
}

# Report all measurements before enforcing the regression limits.
measure() {
    label=$1
    limit=$2
    shift 2
    run "$scanner" "$@"
    counts=$(cat "$scratch/counts")
    printf '%s: %s\n' "$label" "$counts"
    if [ "$counts" != "$limit" ]; then
        failed=1
    fi
}

failed=0
measure unsupported 'realpath=0 stat=0' srt /media/test.mkv 0 0 1
measure no-subtitles 'realpath=0 stat=0' "$matroska" /media/test.mkv 0 0 1 no-subtitles
measure eligible 'realpath=1 stat=1' "$matroska" /media/test.mkv 0 1 1
[ "$failed" = 0 ] || exit 1

run "$scanner" "$matroska" /media/test.WEBM 0 1 1
run "$scanner" "$mp4" /media/test.mp4 7 1 1
run "$scanner" "$matroska" /media/test.mkv 0 0 unset
run "$scanner" "$matroska" /media/test.mkv 0 0 true
run "$other" "$matroska" /media/test.mkv 0 0 1
run "$scratch/Plex Media Scanner.original" "$matroska" /media/test.mkv 0 0 1
run "$scanner" "$matroska" /media/test.mkv -5 0 1
run "$scanner" srt /media/test.srt 0 0 1
run "$scanner" "$mp4" /media/test.mov 0 0 1
run "$scanner" "$mp4" /media/test.WEBM 0 0 1
run "$scanner" "$matroska" /media/test.mp4 0 0 1
run "$scanner" "$matroska" /media/test.srt 0 0 1
run "$scanner" "$matroska" /media/mislabeled.mkv 0 0 1
run "$scanner" "$matroska" /media/directory.mkv 0 0 1
run "$scanner" "$matroska" /media/nonexistent.mkv 0 0 1
run "$scanner" "$matroska" "$scratch/outside.mkv" 0 0 1
run "$scanner" "$matroska" "$scratch/inside.mkv" 0 0 1
run "$scanner" "$mp4" https://example.invalid/media/test.mp4 0 0 1
run "$scanner" "$matroska" /media/outside.mkv 0 0 1

mkdir -p /media/library /media/library-extra /media/shows/series /media/vault/videos \
    /media/vault/videos-extra /media/vault/episodes
touch /media/vault/videos/film.mkv /media/vault/videos/film.srt \
    /media/vault/videos-extra/film.mkv /media/vault/episodes/episode.mkv
ln -s /media/vault/videos/film.mkv /media/library/film.mkv
ln -s /media/vault/videos/film.srt /media/library/film.srt
ln -s /media/vault/videos/film.mkv /media/library-extra/film.mkv
ln -s /media/vault/episodes/episode.mkv /media/shows/series/episode.mkv
ln -s /media/vault/episodes/episode.mkv /media/library/wrong-pair.mkv
ln -s /media/vault/videos-extra/film.mkv /media/library/wrong-prefix.mkv
ln -s "$scratch/outside.mkv" /media/library/escape.mkv

roots='/media/library=/media/vault/videos;/media/shows=/media/vault/episodes'
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/library/film.mkv 0 1 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$mp4" /media/shows/series/episode.mkv 0 1 1
PSF_ROOT_PAIRS="$roots" run "$scanner" srt /media/library/film.srt 0 0 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/test.mkv 0 0 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/library/wrong-pair.mkv 0 0 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/library/wrong-prefix.mkv 0 0 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/library/escape.mkv 0 0 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/library-extra/film.mkv 0 0 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/library/../library/film.mkv 0 0 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/library/./film.mkv 0 0 1
PSF_ROOT_PAIRS="$roots" run "$scanner" "$matroska" /media/library//film.mkv 0 0 1
diagnostic=warning=invalid_root_pairs
PSF_ROOT_PAIRS='' run "$scanner" "$matroska" /media/test.mkv 0 0 1

for malformed in '/media/bad' '/media/bad=' '=/media/bad' '/=/media/bad' '/media/bad=/' \
    '/media/bad=relative' '/media/bad=/media/../bad' '/media/bad/=/media/vault' \
    '/media/bad=/media=b' ''; do
    PSF_ROOT_PAIRS="$roots;$malformed" run "$scanner" "$matroska" /media/library/film.mkv 0 0 1
done

PSF_ROOT_PAIRS=malformed run "$scanner" "$matroska" /media/test.mkv 0 0 1 repeat
PSF_ROOT_PAIRS=malformed run "$scanner" "$matroska" /media/nonexistent.mkv 0 0 1
PSF_ROOT_PAIRS=malformed run "$scanner" srt /media/test.mkv 0 0 1
PSF_ROOT_PAIRS=malformed run "$scanner" "$matroska" /media/test.mkv 0 0 1 no-subtitles
diagnostic=
PSF_DEBUG=true run "$scanner" srt /media/test.mkv 0 0 1
export PSF_DEBUG=1
PSF_ROOT_PAIRS=malformed run "$other" "$matroska" /media/test.mkv 0 0 1
PSF_ROOT_PAIRS=malformed run "$scanner" "$matroska" /media/test.mkv 0 0 unset
PSF_ROOT_PAIRS=malformed run "$scanner" "$matroska" /media/test.mkv -5 0 1
run "$scanner" "$matroska" /media/test.mkv 0 1 1
diagnostic=warning=invalid_root_pairs PSF_ROOT_PAIRS=malformed \
    run "$scanner" "$matroska" /media/test.mkv 0 0 1 repeat
diagnostic=skip=unsupported_format run "$scanner" srt /media/test.mkv 0 0 1
diagnostic=skip=unsupported_format run "$scanner" "$mp4" /media/test.mov 0 0 1
diagnostic=skip=unmatched_path PSF_ROOT_PAIRS="$roots" \
    run "$scanner" "$matroska" /media/library/wrong-pair.mkv 0 0 1
diagnostic=skip=unmatched_path run "$scanner" "$matroska" "$scratch/inside.mkv" 0 0 1
diagnostic=skip=invalid_path run "$scanner" "$matroska" /media/./test.mkv 0 0 1
diagnostic=skip=unresolved_path run "$scanner" "$matroska" /media/nonexistent.mkv 0 0 1
diagnostic=skip=not_regular_file run "$scanner" "$matroska" /media/directory.mkv 0 0 1
diagnostic=skip=no_subtitles run "$scanner" "$matroska" /media/test.mkv 0 0 1 no-subtitles

printf '%s\n' 'Filter scenarios passed (return values, streams, activation, format, paths, sidecars and diagnostics)'
