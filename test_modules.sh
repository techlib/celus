#!/usr/bin/env bash
BASEDIR=$(dirname "$0")

declare -A SKIP
for arg in "$@"; do
    SKIP["$arg"]=1
done

parts=()
for init in "$BASEDIR/apps/"*/__init__.py; do
    module=$(basename "$(dirname "$init")")
    if [[ -z "${SKIP[$module]}" ]]; then
        parts+=("--cov=$module")
    fi
done

echo "${parts[*]}"
