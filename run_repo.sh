#!/bin/bash
# usage: ./run_repo.sh <git url> <short name>
set -e
url=$1
name=$2
mkdir -p "$(dirname "$0")/repos"
cd "$(dirname "$0")/repos"
[ -d "$name" ] || git clone "$url" "$name"
cd "$name"
git log --no-merges --name-status -M --pretty=format:'--%h|%aN|%ad|%s' --date=short > ../${name}_log2.txt
git ls-files > ../${name}_files.txt
cd ../..
echo "===== $name: all source files ====="
python validate.py repos/${name}_log2.txt repos/${name}_files.txt
echo "===== $name: test files excluded ====="
python validate.py repos/${name}_log2.txt repos/${name}_files.txt notests
