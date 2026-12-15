#!/bin/sh
set -eu

context=${PSF_DOCKER_CONTEXT:-$(docker context show)}
endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}' "$context")
case "$endpoint" in
    unix:///*) ;;
    *) printf '%s\n' 'Expected a local Docker Unix socket' >&2; exit 1 ;;
esac
if [ ! -S "${endpoint#unix://}" ]; then
    printf '%s\n' 'Expected an existing local Docker Unix socket' >&2
    exit 1
fi
docker_local() {
    DOCKER_CONTEXT='' docker --host "$endpoint" "$@"
}

bundle=${1:?pass the absolute bundle path}
if command -v sha256sum >/dev/null 2>&1; then
    pin=$(sha256sum "$bundle/SHA256SUMS")
else
    pin=$(shasum -a 256 "$bundle/SHA256SUMS")
fi
pin=${pin%% *}
root=$(CDPATH='' cd -- "$(dirname -- "$0")/../.." && pwd)
compat="$root/runtime/compat.tsv"
if ! cmp -s "$compat" "$bundle/compat.tsv"; then
    printf '%s\n' 'Runtime bundle compatibility table differs from the repository' >&2
    exit 1
fi

run() {
    docker_local run --rm --pull never --network none --platform linux/amd64 \
        --mount "type=bind,src=$bundle,dst=/opt/plex-subtitle-filter,readonly" \
        -e "VERSION=${PSF_TEST_VERSION-docker}" -e "PSF_BUNDLE_SHA256=${PSF_TEST_PIN-$pin}" "$@"
}

reject() {
    expected=$1
    shift
    status=0
    output=$(run "$@" 2>&1) || status=$?
    if [ "$status" -ne 78 ] || ! printf '%s\n' "$output" | grep -F "$expected"; then
        printf 'Expected refusal (%s), got status %s: %s\n' "$expected" "$status" "$output" >&2
        exit 1
    fi
}

exercise_image() {
    image=$1
    printf 'Testing runtime %s\n' "$image"
    start=/opt/plex-subtitle-filter/start
    run --entrypoint "$start" "$image" --check
    (
        PSF_TEST_VERSION=latest reject 'VERSION=docker is required' --entrypoint "$start" "$image" --check
    )
    (
        PSF_TEST_PIN='' reject 'PSF_BUNDLE_SHA256 must be 64 lowercase hexadecimal characters' \
            --entrypoint "$start" "$image" --check
    )
    (
        PSF_TEST_PIN=0000000000000000000000000000000000000000000000000000000000000000 \
            reject 'bundle manifest hash mismatch' --entrypoint "$start" "$image" --check
    )

    # Evaluate variables inside the disposable Plex container.
    # shellcheck disable=SC2016
    run --entrypoint /bin/sh "$image" -ec '
        start=/opt/plex-subtitle-filter/start
        scanner="/usr/lib/plexmediaserver/Plex Media Scanner"
        "$start" --check
        test ! -e "$scanner.original"
        "$start" --install-only
        test -x "$scanner.original"
        cmp -s "$scanner" /opt/plex-subtitle-filter/scanner
        before=$(stat -c "%i" "$scanner.original")
        "$start" --install-only
        test "$before" = "$(stat -c "%i" "$scanner.original")"
        "$start" --check
        PSF_BUNDLE_SHA256= "$scanner" --analyze-deeply && exit 1
        test "$?" -eq 78
        printf "\n" >> "$scanner"
        "$start" --check && exit 1
        test "$?" -eq 78
    '

    # Simulate a process being killed between creating the hard link and renaming
    # the wrapper. A separate copy of the stock scanner must still be rejected.
    # shellcheck disable=SC2016
    run --entrypoint /bin/sh "$image" -ec '
        start=/opt/plex-subtitle-filter/start
        scanner="/usr/lib/plexmediaserver/Plex Media Scanner"
        original="$scanner.original"
        cp -p -- "$scanner" "$original"
        "$start" --check && exit 1
        test "$?" -eq 78
        rm -- "$original"
        ln -- "$scanner" "$original"
        before=$(stat -c "%i" "$scanner")
        "$start" --check
        test "$before" = "$(stat -c "%i" "$scanner")"
        "$start" --install-only
        cmp -s "$scanner" /opt/plex-subtitle-filter/scanner
        test "$before" = "$(stat -c "%i" "$original")"
        "$start" --check
    '
}

tab=$(printf '\t')
tested=0
while IFS="$tab" read -r _version digest _checksums; do
    exercise_image "lscr.io/linuxserver/plex@$digest" </dev/null
    tested=$((tested + 1))
done < "$compat"
if [ "$tested" -eq 0 ]; then
    printf '%s\n' 'No pinned images in the repository compatibility table' >&2
    exit 1
fi

printf '%s\n' 'Runtime check, refusal, idempotent install and interrupted install recovery scenarios passed'
