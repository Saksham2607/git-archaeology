#!/bin/bash
cd "$(dirname "$0")"
for name in flask requests click httpx black pytest express axios vuecore gin cobra ripgrep gson redis; do
  python export.py $name
done
ls -lh site/data