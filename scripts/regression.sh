#!/bin/sh
set -eu

usage() {
    printf 'Usage: %s [fast | full [--context NAME] [--qemu FILE]]\n' "$0"
}

mode=${1:-fast}
case "$mode" in
    -h|--help) usage; exit 0 ;;
    fast|full) if [ "$#" -gt 0 ]; then shift; fi ;;
    *) usage >&2; exit 64 ;;
esac

context=${PSF_DOCKER_CONTEXT:-default}
qemu=
while [ "$#" -gt 0 ]; do
    if [ "$mode" != full ] || [ "$#" -lt 2 ] || [ -z "$2" ]; then
        usage >&2
        exit 64
    fi
    case "$1" in
        --context) context=$2 ;;
        --qemu) qemu=$2 ;;
        *) usage >&2; exit 64 ;;
    esac
    shift 2
done

case "$qemu" in
    /*|'') ;;
    *) qemu="$(pwd -P)/$qemu" ;;
esac
root=$(CDPATH='' cd -- "$(dirname -- "$0")/.." && pwd -P)
cd "$root"
make docs test

if [ "$mode" = full ]; then
    unset DOCKER_CONTEXT DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH
    PSF_DOCKER_CONTEXT=$context
    export PSF_DOCKER_CONTEXT

    scripts/build.sh
    tests/unit/runtime.sh "$root/build/bundle"

    set -- --context "$context"
    if [ -n "$qemu" ]; then
        set -- "$@" --qemu "$qemu"
    fi
    python3 tests/integration/run.py "$@"
    python3 tests/integration/layout.py "$@"
fi
