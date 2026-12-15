#!/bin/sh
# Each test links its own bin/opencode here. Keep $0, the arguments and
# the process group intact while reading that case's private script.
case "$0" in
	/*/opencode) ;;
	*) exit 99 ;;
esac
# shellcheck disable=SC1090
. "$0.fixture"
