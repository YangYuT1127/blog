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

# 按钮长什么样、放在哪：不同页面风格不同，用变体区分
VARIANTS = {
    # 默认：页脚一条安静的描边胶囊，深浅色页面都不突兀
    'neutral': {'slot': '', 'css': ''},

    # 深色工具界面里要醒目：实心暖金胶囊 + 一点外发光
    'accent': {'slot': 'yyb-slot-accent', 'css': '''
.yyb-slot-accent{justify-content:center;padding:0;margin-top:13px}
.yyb-slot-accent .yyb-entry{opacity:1;border:0;background:#FFC65C;color:#151C2C;
  font-weight:700;font-size:13.5px;letter-spacing:.14em;padding:9px 19px;border-radius:999px;
  box-shadow:0 10px 26px -12px rgba(255,198,92,.85),0 0 0 1px rgba(255,198,92,.5);
  transition:transform .35s cubic-bezier(.16,1,.3,1),box-shadow .35s ease,background .25s ease}
.yyb-slot-accent .yyb-entry:hover{background:#FFD98E;transform:translateY(-1px);
  box-shadow:0 14px 32px -14px rgba(255,198,92,1),0 0 0 1px rgba(255,198,92,.7)}
'''},

    # 蓝色导航条右侧，和站名两端对齐：白色描边胶囊
    'nav': {'slot': 'yyb-slot-nav', 'css': '''
.yyb-slot-nav{display:inline-flex;padding:0;margin-left:auto;flex:none}
.yyb-slot-nav .yyb-entry{opacity:1;border:1px solid rgba(255,255,255,.6);color:#fff;
  font-size:14px;line-height:1;padding:9px 15px;border-radius:8px;background:rgba(255,255,255,.10);
  transition:background .25s ease,border-color .25s ease,transform .35s cubic-bezier(.16,1,.3,1)}
.yyb-slot-nav .yyb-entry:hover{background:rgba(255,255,255,.22);border-color:#fff;transform:translateY(-1px)}
.yyb-navgroup{display:flex;align-items:center;gap:8px;margin-left:auto;flex:none}
.yyb-navgroup .yyb-slot-nav{margin-left:0}
/* 手机上站点自己的样式会把导航竖排、按钮拉满宽：这里让按钮组单独一行靠右，且按钮保持自适应宽度 */
@media (max-width:767px){
  .yyb-navgroup{align-self:flex-end;flex-direction:row!important;align-items:center;gap:6px;margin:0}
  .yyb-navgroup button{width:auto!important}
  .yyb-navgroup .yyb-entry{padding:7px 11px;font-size:12.5px}
  .yyb-navgroup #backToHome{padding:6px 9px;font-size:12px}}
'''},

    # 和页面自己的主按钮同色（默认蓝）：实心圆角按钮，视觉上像同一个按钮家族
    'solid': {'slot': 'yyb-slot-solid', 'css': '''
.yyb-slot-solid{justify-content:center;padding:0;margin-top:12px}
.yyb-slot-solid .yyb-entry{opacity:1;border:0;background:__COLOR__;color:#fff;
  font-weight:600;font-size:14px;letter-spacing:.06em;padding:10px 22px;border-radius:10px;
  box-shadow:0 10px 24px -12px __COLOR__;
  transition:transform .35s cubic-bezier(.16,1,.3,1),filter .25s ease,box-shadow .25s ease}
.yyb-slot-solid .yyb-entry:hover{filter:brightness(1.14);transform:translateY(-1px);
  box-shadow:0 14px 30px -14px __COLOR__}
'''},
}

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


def make_snippet(tpl, blog_src, variant='neutral', mount=None, move=None, color=None):
    v = VARIANTS.get(variant, VARIANTS['neutral'])
    out = (tpl.replace('__BLOG_SRC__', blog_src)
              .replace('__MOUNT__', json.dumps(mount) if mount else 'null')
              .replace('__MOVE__', json.dumps(move) if move else 'null')
              .replace('__SLOT_MOD__', v['slot'])
              .replace('__EXTRA_CSS__', v['css'].replace('__COLOR__', color or '#2563eb')))
    return out


def strip_extras(html, patterns):
    """删掉页面里旧的作者信息（正则逐条替换）"""
    for item in patterns:
        flags = re.S if 's' in item.get('flags', '') else 0
        html = re.sub(item['pattern'], '', html, flags=flags)
    return html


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
                if remove:
                    new = strip_block(html)
                    if new != html:
                        if push:
                            p.write_text(new)
                        changed.append(page)
                    continue
                # 先清掉页面里旧的作者信息，再按变体/位置生成片段
                html = strip_extras(html, t.get('strip', []))
                blog_rel = str(pathlib.PurePosixPath(blog_dir) / blog)
                block = make_snippet(snippet, rel_src(page, blog_rel, root),
                                     t.get('variant', 'neutral'), t.get('mount'),
                                     t.get('move'), t.get('color'))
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
