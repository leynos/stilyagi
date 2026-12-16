#!/bin/sh
# Format vendored Markdown exactly as `make check-fmt` does, and nothing else.
#
# The guide-vendoring tool from `agent-helper-scripts` runs one formatter
# command over the files it writes, appending `--` and the paths. That leaves
# room for one command only, but this repository's format gate runs two:
# `mdtablefix` for tables, prose wrapping and fences, and `ruff format`, which
# since Ruff 0.16 formats Python code blocks inside Markdown. A vendored guide
# formatted by only the first fails `make check-fmt` on the second.
#
# This wrapper runs both, in the order `make fmt` uses, and drops the `--` the
# vendoring tool inserts so each tool receives the paths directly.
#
# Usage:
#
#     vendor-guide-formatter.sh -- docs/cmd-mox-users-guide.md ...
#
# Record the vendoring tool's revision alongside any guide it produces; this
# file is repository-owned and may change independently of it.

set -eu

if [ "${1:-}" = "--" ]; then
    shift
fi

if [ "$#" -eq 0 ]; then
    printf 'vendor-guide-formatter.sh: no paths given\n' >&2
    exit 2
fi

repository_root=$(cd -- "$(dirname -- "$0")/.." && pwd)

# The vendoring tool passes the paths as it was given them, relative to the
# caller's working directory. Absolutize them first: the tools below run from
# the repository root, where a relative path from a subdirectory would point
# somewhere else.
#
# The absolutized paths replace the positional parameters, rather than being
# appended to them, so a filename containing a space stays one argument. A
# `for` loop over `"$@"` expands the list once, before the first iteration, so
# rewriting `"$@"` inside the loop cannot disturb the iteration; the loop body
# takes the next original path from the front and rebuilds the list behind it.
for path in "$@"; do
    case $path in
        /*) absolute=$path ;;
        *) absolute=$PWD/$path ;;
    esac
    shift
    set -- "$@" "$absolute"
done

# Keep the flags in step with `MDTABLEFIX_RULES` and `RUFF_VERSION` in the
# Makefile. They are restated because the vendoring tool calls this script
# outside Make, and a guide formatted under different rules than the gate
# applies would fail `make check-fmt` the moment it was committed.
mdtablefix --in-place --wrap --renumber --breaks --ellipsis --fences -- "$@"

# `ruff format` reads `[tool.ruff]` from the working directory, so run it from
# the repository root; the vendoring tool may be invoked from a subdirectory.
# Each cache assignment is quoted so a repository path containing a space
# reaches `env` as one argument rather than as a word-split command name.
(
    cd "$repository_root" || exit 1
    env "UV_CACHE_DIR=$repository_root/.uv-cache" \
        "UV_TOOL_DIR=$repository_root/.uv-tools" \
        uv tool run ruff@0.16.4 format --quiet -- "$@"
)
