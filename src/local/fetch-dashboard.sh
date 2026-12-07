#!/usr/bin/env sh
# Tải ảnh dashboard mới nhất từ GitHub Pages của mrjk555/kindle-dash
"$(dirname "$0")/../xh" -d -q -o "$1" get https://mrjk555.github.io/kindle-dash/dashboard.png
