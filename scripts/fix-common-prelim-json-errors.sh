#!/usr/bin/env bash
# Make the dashes and the spaces of newly read volumes the usual ones. A dry run, unless told:
#
#   bash scripts/fix-common-prelim-json-errors.sh 7
#   bash scripts/fix-common-prelim-json-errors.sh 7 --write
#
# READ THE DRY RUN FIRST. Volumes 1 to 31 were done long ago, and what it still finds in them is
# as Barks lettered it: the coins in Vol. 7 image 135, a price list, a formula, a count aloud.
set -euo pipefail

if (($# < 1 || $# > 2)) || [[ "${2:---write}" != "--write" ]]; then
    echo "Usage: $0 VOLUMES [--write]" >&2
    exit 2
fi

replace() {
    uv run barks-speech replace --regex "$1" "$2" --volume "${@:3}"
}

replace " - " " \u2014 " "$@"
replace " -\n" " \u2014\n" "$@"
replace " -$" " \u2014" "$@"
replace "^- " "\u2014 " "$@"
replace " -- " " \u2014 " "$@"
replace " --\n" " \u2014\n" "$@"
replace " --$" " \u2014" "$@"
replace "^-- " "\u2014 " "$@"

replace "(\w) ([!?])" "\1\2" "$@"
replace "(\w)\u2014(\w)" "\1 \u2014 \2" "$@"
