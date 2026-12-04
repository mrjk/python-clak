#!/bin/bash
# Run all python files in a specific directory, in parallel

set -eu -o pipefail

run_python_files ()
{
  local src_dir="$1"
  local pattern="${2:-*.py}"
  local jobs="${JOBS:-$(nproc)}"
  local out_dir
  out_dir=$(mktemp -d)
  trap 'rm -rf "$out_dir"' RETURN

  export out_dir
  # shellcheck disable=SC2016
  run_one() {
    local f="$1"
    if python "$f" >"$out_dir/$(basename "$f").log" 2>&1; then
      echo "OK" >"$out_dir/$(basename "$f").status"
    else
      echo "KO" >"$out_dir/$(basename "$f").status"
    fi
  }
  export -f run_one

  # shellcheck disable=SC2016
  find "$src_dir" -maxdepth 1 -name "$pattern" -print0 | sort -z \
    | xargs -0 -P "$jobs" -I{} bash -c 'run_one "$1"' _ {}

  # Report in a stable order
  local failed=0 list="" f name
  for f in "$src_dir"/$pattern; do
    name=$(basename "$f")
    echo -e "\n=========================="
    echo "Run $f"
    cat "$out_dir/$name.log"
    if [[ "$(cat "$out_dir/$name.status")" == "OK" ]]; then
      echo "OK: Passed $f"
    else
      echo "KO: Failed $f"
      failed=$(( failed + 1 ))
      list="${list} $f"
    fi
  done

  if [[ "$failed" -ne 0 ]]; then
    echo -e "\n=========================="
    echo "KO: FAILED $failed times: $list"
    return 1
  fi
}

run_python_files "$@"

echo -e "\n=========================="
echo "All tests passed"
