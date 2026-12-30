#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把「关于作者」一键同步进各个 GitHub 项目

    python3 sync_projects.py              # 只看会改什么（dry run）
    python3 sync_projects.py --push       # 真改 + 提交 + 推送

每个项目要做什么，全写在 projects.json：
    mode = "inject"   把 snippet.html 注入到页面里（YY-ABOUT 标记之间原地替换），
                      并把 blog-offline.html 放到 blog_dir
    mode = "blogfile" 只刷新项目里那份博客文件（比如已自带弹层实现的 lan-collab）
    mode = "skip"     完全不动（只留个说明）

幂等：内容没变就不提交；重复跑多少次都安全。
"""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
CACHE = pathlib.Path(os.environ.get('PROJ_CACHE', pathlib.Path.home() / '.cache' / 'proj-repos'))
DIST = HERE / 'dist'
GH_NAME = 'YangYuT1127'
GH_EMAIL = '169978659+YangYuT1127@users.noreply.github.com'

START = '<!-- YY-ABOUT:START'
END = '<!-- YY-ABOUT:END -->'


def run(*args, cwd=None, check=True):
    return subprocess.run(args, cwd=str(cwd) if cwd else None, text=True,
                          capture_output=True, check=check)


def ensure_repo(slug):
    """clone 或 pull 到缓存目录，返回本地路径"""
    path = CACHE / slug.split('/')[-1]
    if (path / '.git').exists():
        run('git', 'fetch', '--quiet', 'origin', cwd=path)
        run('git', 'reset', '--hard', '--quiet', 'origin/HEAD', cwd=path)
    else:
        CACHE.mkdir(parents=True, exist_ok=True)
        r = run('gh', 'repo', 'clone', slug, str(path), check=False)
        if not (path / '.git').exists():
            raise SystemExit('克隆失败 %s：%s' % (slug, r.stderr.strip()))
    return path


def inject_block(html, block):
    """已有 YY-ABOUT 段就原地替换，没有就插到 </body> 前"""
    i = html.find(START)
    if i >= 0:
        j = html.find(END, i)
        if j < 0:
            raise SystemExit('页面里 YY-ABOUT 标记不配对，先手工修一下')
        tail = html[j + len(END):].lstrip('\n')
        return html[:i] + block.rstrip('\n') + '\n\n' + tail, 'replaced'
    k = html.lower().rfind('</body>')
    if k < 0:
        return None, 'no-body'
    return html[:k] + block.rstrip('\n') + '\n\n' + html[k:], 'inserted'


def rel_src(page, blog_rel, root):
    """页面 → 博客文件 的相对路径（都相对仓库根）"""
    rel = os.path.relpath(root / blog_rel, (root / page).parent)
    return './' + rel.replace(os.sep, '/')


def strip_block(html):
    """删掉 YY-ABOUT 段（连同它前后多出来的空行）"""
    i = html.find(START)
    if i < 0:
        return html
    j = html.find(END, i)
    if j < 0:
        return html
    rest = html[j + len(END):].lstrip('\n')
    return html[:i].rstrip('\n') + '\n' + rest


def main():
    push = '--push' in sys.argv
    remove = '--remove' in sys.argv
    only = None
    for a in sys.argv[1:]:
        if a.startswith('--only='):
            only = a.split('=', 1)[1]

    cfg = json.loads((HERE / 'projects.json').read_text())
    blog = cfg['blog_file']
    snippet = (HERE / 'snippet.html').read_text()
    offline = DIST / blog
    if not offline.exists():
        raise SystemExit('先在 blog-src 里跑一次 build.py（缺 %s）' % offline)

    mode_txt = '移除模式' if remove else ('推送模式' if push else 'dry run，不写入')
    print('同步目标 %d 个 ｜ %s' % (len(cfg['targets']), mode_txt))
    rows = []
    for t in cfg['targets']:
        slug, mode = t['repo'], t.get('mode', 'inject')
        name = slug.split('/')[-1]
        if only and only != name:
            continue
        if mode == 'skip':
            rows.append((name, '跳过', t.get('note', '')))
            continue

        root = ensure_repo(slug)
        changed = []

        if mode == 'blogfile':
            dst = root / t['blog_path']
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or dst.read_bytes() != offline.read_bytes():
                if push:
                    shutil.copyfile(offline, dst)
                changed.append(t['blog_path'])

        elif mode == 'inject':
            blog_dir = t.get('blog_dir', '.')
            blog_dst = root / blog_dir / blog
            if remove:
                if blog_dst.exists():
                    if push:
                        blog_dst.unlink()
                    changed.append(str(pathlib.PurePosixPath(blog_dir) / blog))
            elif not blog_dst.exists() or blog_dst.read_bytes() != offline.read_bytes():
                if push:
                    blog_dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(offline, blog_dst)
                changed.append(str(pathlib.PurePosixPath(blog_dir) / blog))

            for page in t['pages']:
                p = root / page
                if not p.exists():
                    rows.append((name, '缺页面 ' + page, ''))
                    continue
                html = p.read_text()
                blog_rel = str(pathlib.PurePosixPath(blog_dir) / blog)
                block = snippet.replace('__BLOG_SRC__', rel_src(page, blog_rel, root))
                new, how = inject_block(html, block)
                if new is None:
                    rows.append((name, page + ' 里找不到 </body>', ''))
                    continue
                if new != html:
                    if push:
                        p.write_text(new)
                    changed.append(page)

        if not changed:
            rows.append((name, '已是最新', ''))
            continue
        if not push:
            rows.append((name, '将更新', ', '.join(changed)))
            continue

        env = dict(os.environ, GIT_AUTHOR_NAME=GH_NAME, GIT_AUTHOR_EMAIL=GH_EMAIL,
                   GIT_COMMITTER_NAME=GH_NAME, GIT_COMMITTER_EMAIL=GH_EMAIL)
        subprocess.run(('git', 'add', '-A'), cwd=str(root), env=env, check=True,
                       capture_output=True)
        st = subprocess.run(('git', 'status', '--porcelain'), cwd=str(root),
                            capture_output=True, text=True).stdout.strip()
        if not st:
            rows.append((name, '已是最新', ''))
            continue
        subprocess.run(('git', 'commit', '-m', '关于作者：同步博客最新版本'), cwd=str(root),
                       env=env, check=True, capture_output=True)
        r = subprocess.run(('git', 'push', 'origin', 'HEAD'), cwd=str(root), env=env,
                           capture_output=True, text=True)
        ok = r.returncode == 0
        rows.append((name, '✓ 已推送' if ok else '✕ 推送失败',
                     ', '.join(changed) + ('' if ok else ' | ' + r.stderr.strip()[:120])))

    w = max(len(r[0]) for r in rows) + 2
    print()
    for name, status, detail in rows:
        print('  %-*s %-12s %s' % (w, name, status, detail))
    if not push:
        print('\n（dry run。加 --push 才会真的改文件并推送）')


if __name__ == '__main__':
    main()
