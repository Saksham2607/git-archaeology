#!/bin/bash
cd ~/projects/git-archaeology
echo "repo|mode|files|fix_commits|rand10|best10|churn10|sig10|all10|rand20|best20|churn20|sig20|all20|gone" > results.txt
while read -r url name; do
  [ -z "$url" ] && continue
  echo "running $name ..."
  out=$(./run_repo.sh "$url" "$name" 2>&1 < /dev/null) || echo "FAILED: $name"
  echo "$out" | grep '^SUMMARY' | sed 's/^SUMMARY|//' >> results.txt
done <<'EOF'
https://github.com/pallets/flask.git flask
https://github.com/psf/requests.git requests
https://github.com/pallets/click.git click
https://github.com/encode/httpx.git httpx
https://github.com/psf/black.git black
https://github.com/pytest-dev/pytest.git pytest
https://github.com/expressjs/express.git express
https://github.com/axios/axios.git axios
https://github.com/vuejs/core.git vuecore
https://github.com/gin-gonic/gin.git gin
https://github.com/spf13/cobra.git cobra
https://github.com/BurntSushi/ripgrep.git ripgrep
https://github.com/google/gson.git gson
https://github.com/redis/redis.git redis
EOF
echo
cat results.txt