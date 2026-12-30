#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""YangYu's Blog 一键同步

只改 works.json（作品 / 壁纸 / 站内 README），然后：

    python3 build.py            # 只生成到 dist/，不提交
    python3 build.py --push     # 生成 + 推送到 GitHub（博客仓库、lan-collab）

产物：
    dist/index.html             在线版（图片走平台托管地址，给 GitHub Pages 用）
    dist/blog-offline.html      离线版（图片全部内嵌，断网 / 双击可开）
    dist/关于作者-片段.html      挂到别的作品里的 4KB 片段（配 blog-offline.html 同目录）
"""

import io
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
DIST = HERE / 'dist'
def _pick(*cands):
    for c in cands:
        if c and pathlib.Path(c).exists():
            return pathlib.Path(c)
    return pathlib.Path('')

# 博客仓库：默认就是本文件所在目录的上一级（blog-src 放在仓库根里）
REPO_BLOG = _pick(os.environ.get('BLOG_REPO'), HERE.parent)
# 协作台仓库：不在博客仓库里，靠环境变量或常见路径找，找不到就跳过这一步
REPO_LAN = _pick(os.environ.get('LAN_REPO'), HERE.parent.parent / 'lan-collab',
                 pathlib.Path.home() / 'lan-collab', '/home/user/.cache/lan-collab')
GH_EMAIL = '169978659+YangYuT1127@users.noreply.github.com'
GH_NAME = 'YangYuT1127'

SIZES = {'avatar': (260, 'jpg', 90), 'starry': (1280, 'jpg', 68),
         'qr': (400, 'png', 90), 'art': (480, 'jpg', 68)}


# ---------------------------------------------------------------- 渲染
def esc(t):
    return (t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;'))


def rich(t):
    """行内 `code` → <code>，其余转义"""
    t = esc(t)
    return re.sub(r'`([^`]+)`', lambda m: '<code>%s</code>' % m.group(1), t)


def render_cards(works):
    out = []
    for i, w in enumerate(works):
        out.append('            <article class="wcard" data-i="%d" tabindex="0" role="button" '
                   'aria-label="%s 项目说明">' % (i, esc(w['name'])))
        out.append('              <span class="nm">%s</span>' % esc(w['name']))
        out.append('              <span class="yr">%s</span>' % esc(w['tech']))
        out.append('              <span class="ds">%s</span>' % rich(w['desc']))
        out.append('              <span class="peek">阅读 README <svg viewBox="0 0 12 12" fill="none" '
                   'stroke="currentColor" stroke-width="1.4"><path d="M3 9L9 3M9 3H4.4M9 3v4.6"/></svg></span>')
        out.append('            </article>')
    return '\n'.join(out)


def render_panes(works):
    out = []
    for i, w in enumerate(works):
        head = '        <div class="rd-body" data-rd="%d"%s>' % (i, ' on' if i == 0 else '')
        warp = [head]
        in_ul = False
        for line in w['readme']:
            line = line.rstrip()
            if not line:
                continue
            if line.startswith('- '):
                if not in_ul:
                    warp.append('          <ul>')
                    in_ul = True
                warp.append('            <li>%s</li>' % rich(line[2:]))
            else:
                if in_ul:
                    warp.append('          </ul>')
                    in_ul = False
                if line.startswith('## '):
                    warp.append('          <h4>%s</h4>' % rich(line[3:]))
                else:
                    warp.append('          <p>%s</p>' % rich(line))
        if in_ul:
            warp.append('          </ul>')
        warp.append('        </div>')
        out.append('\n'.join(warp))
    return '\n\n'.join(out)


def render_arts(arts, resolve):
    return ','.join("'%s'" % resolve(a['file']) for a in arts)


# ---------------------------------------------------------------- 内嵌图
def data_uri(path, width, fmt, quality):
    from PIL import Image
    im = Image.open(path)
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    if fmt == 'png':
        # 二维码是纯点阵，量化到 32 色后体积降到原来 1/5，扫起来照样清楚
        im.convert('RGB').quantize(colors=32).save(buf, 'PNG', optimize=True)
        mime = 'image/png'
    else:
        im.convert('RGB').save(buf, 'JPEG', quality=quality, optimize=True, progressive=True)
        mime = 'image/jpeg'
    import base64
    return 'data:%s;base64,%s' % (mime, base64.b64encode(buf.getvalue()).decode())


def build_offline(tpl, cfg):
    cache = {}

    def inline(path):
        if path in cache:
            return cache[path]
        p = HERE / path
        key = 'art' if os.path.basename(path).startswith('art') else os.path.basename(path).split('.')[0]
        w, fmt, q = SIZES.get(key, (520, 'jpg', 72))
        cache[path] = data_uri(p, w, fmt, q)
        return cache[path]

    s = tpl
    for name, m in cfg['media'].items():
        s = s.replace('__MEDIA:%s__' % name, inline(m['file']))
    s = s.replace('var ARTS=[/*WORKS:ARTS*/];', 'var ARTS=[' + render_arts(cfg['arts'], inline) + '];')
    return s


# ---------------------------------------------------------------- 片段
# ---------------------------------------------------------------- 发布
def git_push(repo, files, message, remove=()):
    if not repo.exists() or not (repo / '.git').exists():
        print('  ! 跳过（目录不存在）:', repo)
        return
    for f in files:
        src = DIST / f[0] if isinstance(f, tuple) else DIST / f
        dst = repo / (f[1] if isinstance(f, tuple) else f)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        print('  → %s' % dst)
    for r in remove:
        p = repo / r
        if p.exists():
            p.unlink()
            print('  ✕ %s' % p)
    env = dict(os.environ, GIT_AUTHOR_NAME=GH_NAME, GIT_AUTHOR_EMAIL=GH_EMAIL,
               GIT_COMMITTER_NAME=GH_NAME, GIT_COMMITTER_EMAIL=GH_EMAIL)
    run = lambda *a: subprocess.run(a, cwd=str(repo), env=env, check=True,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
    run('git', 'add', '-A')
    st = subprocess.run(('git', 'status', '--porcelain'), cwd=str(repo), env=env,
                        capture_output=True, text=True).stdout.strip()
    if not st:
        print('  = 没有变化，不提交')
        return
    run('git', 'commit', '-m', message)
    run('git', 'push', 'origin', 'HEAD')
    head = subprocess.run(('git', 'log', '-1', '--format=%h %s'), cwd=str(repo),
                          capture_output=True, text=True).stdout.strip()
    print('  ✓ 已推送', head)


def main():
    push = '--push' in sys.argv
    cfg = json.loads((HERE / 'works.json').read_text())
    tpl = (HERE / 'template.html').read_text()
    works, arts = cfg['works'], cfg['arts']
    blog_name = 'blog-offline.html'

    DIST.mkdir(exist_ok=True)

    # 在线版
    online = tpl.replace('<!-- WORKS:CARDS -->', render_cards(works))
    online = online.replace('        <!-- WORKS:PANES -->', render_panes(works))
    online = online.replace('var ARTS=[/*WORKS:ARTS*/];',
                            'var ARTS=[' + render_arts(arts, lambda p: next(
                                x['url'] for x in arts if x['file'] == p)) + '];')
    for name, m in cfg['media'].items():
        online = online.replace('__MEDIA:%s__' % name, m['url'])
    (DIST / 'index.html').write_text(online)

    # 离线版
    offline = build_offline(tpl.replace('<!-- WORKS:CARDS -->', render_cards(works))
                               .replace('        <!-- WORKS:PANES -->', render_panes(works)),
                            cfg)
    (DIST / 'blog-offline.html').write_text(offline)

    # 片段（与 sync_projects.py 注入用的是同一份 snippet.html）
    snippet = (HERE / 'snippet.html').read_text().replace('__BLOG_SRC__', './' + blog_name)
    (DIST / '关于作者-片段.html').write_text(snippet)

    print('作品数 %d ｜ 壁纸 %d 张' % (len(works), len(arts)))
    for n in ('index.html', 'blog-offline.html', '关于作者-片段.html'):
        kb = (DIST / n).stat().st_size / 1024
        print('  dist/%-24s %7.1f KB' % (n, kb))

    if not push:
        print('\n（只生成，未提交。加 --push 才会推送到 GitHub）')
        return

    print('\n推送：')
    git_push(REPO_BLOG,
             ['index.html', 'blog-offline.html'],
             '同步：由 blog-src 重新生成（%d 个作品）' % len(works),
             remove=['about-entry.html'])
    git_push(REPO_LAN,
             [('blog-offline.html', 'web/blog.html')],
             '同步：博客整站更新为最新版本')


if __name__ == '__main__':
    main()
