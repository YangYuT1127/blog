#!/usr/bin/env bash
# 一句话同步：博客整站 + 各个项目里的「关于作者」
#   bash blog-src/sync.sh              只生成，不推送
#   bash blog-src/sync.sh --push       生成 + 提交 + 推送
set -e
cd "$(dirname "$0")"
PUSH=""
[ "$1" = "--push" ] && PUSH="--push"
python3 build.py $PUSH
echo
python3 sync_projects.py $PUSH
