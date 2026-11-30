#!/bin/bash
cd ~/projects/git-archaeology
echo "repo|mode|files|fix_commits|rand10|best10|churn10|sig10|all10|rand20|best20|churn20|sig20|all20|gone|allchg10|allchg20" > results_strict.txt
for name in flask requests click httpx black pytest express axios vuecore gin cobra ripgrep gson redis; do
  python validate.py repos/${name}_log2.txt repos/${name}_files.txt strict 2>&1 | grep '^SUMMARY' | sed 's/^SUMMARY|//' >> results_strict.txt
done
cat results_strict.txt