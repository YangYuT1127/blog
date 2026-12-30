# blog-src · 博客与各项目「关于作者」的唯一数据源

一个文件管所有地方：改 `works.json`（作品、壁纸、站内 README），一条命令同步到 GitHub Pages、lan-collab 里的「关于作者」、以及其它作品要挂的片段。

```
blog-src/
├── works.json        ← 作品 / 壁纸 / 头像·二维码（改这里）
├── template.html     ← 站点骨架（文案、样式、3D 圆环，含三个标记位）
├── media/            ← 本地原图（avatar / starry / qr / art1..art8）
├── snippet.html      ← 「关于作者」注入片段（所有项目共用这一份）
├── projects.json     ← 哪些项目要接、接在哪一页
├── build.py          ← 生成整站 + 推送博客仓库 / lan-collab
├── sync_projects.py  ← 把「关于作者」逐个项目注入 + 推送
├── sync.sh           ← 一句话入口：上面两个一起跑
└── dist/             ← 生成物，别手改
```

## 一条命令同步

```bash
cd blog-src
python3 build.py --push
```

它做四件事：

| 产物 | 去向 |
| --- | --- |
| `dist/index.html` | 博客仓库 `YangYuT1127/blog` 的 `index.html`（图片走平台托管地址）→ Pages 自动更新 |
| `dist/blog-offline.html` | 博客仓库 `blog-offline.html`（图片全部内嵌，断网可开） |
| 同上 | **`lan-collab/web/blog.html`**（协作台点「关于作者」弹出的就是它） |
| `dist/关于作者-片段.html` | 挂到别的作品里用的 3.9KB 片段，配 `blog-offline.html` 同目录 |

两个仓库各自提交、各自 push，提交作者固定为 `YangYuT1127 <169978659+YangYuT1127@users.noreply.github.com>`。不加 `--push` 就只在 `dist/` 生成，可以先看效果再推。

## 加一个作品（只改 works.json）

```json
{
  "name": "新项目名",
  "tech": "Python · SQLite · 原生前端",
  "desc": "一句话介绍，显示在卡片正面。",
  "readme": [
    "第一段普通文字。",
    "## 小标题",
    "- 一条要点",
    "- 另一条要点，行内代码用反引号包起来 `Ctrl+C`"
  ]
}
```

贴到 `works["works"]` 数组里就行，`data-i` 顺序、卡片、README 面板、弹层标题都会自动生成。有三点注意：

1. **壁纸是轮流铺的**，不是每个作品固定一张：卡面按当前槽位取 `arts` 里的图（`ARTS[slot % 8]`），所以 8 张壁纸是个池子。想给某个作品固定壁纸，把它的 `name` 放到数组第一位再调整 `arts` 顺序即可。
2. 想加新壁纸：图片丢进 `media/`（命名 `art9.jpg`），在 `arts` 里补一条 `{"file": "media/art9.jpg", "url": "..."}`。`url` 是给在线版用的可公开访问地址；离线版用 `file` 自动内嵌，`url` 可以随便填个占位。
3. 作品变多时槽位自动排布：桌面 8 格、手机 6 格，多余的卡片会沿环均匀铺开，不用改代码。

## 改站点文案 / 样式

页面本身（首屏题记、关于我标签、联系区、圆环参数）都在 `template.html` 里，直接改那一份，改完照样 `python3 build.py --push`。三个标记位不要删：

```
<!-- WORKS:CARDS -->   卡片列表
var ARTS=[/*WORKS:ARTS*/];   壁纸数组
<!-- WORKS:PANES -->   站内 README 面板
```

## 一句话同步到所有项目

````bash
bash blog-src/sync.sh --push      # 博客 + 每个项目的「关于作者」，一次搞定
````

它先跑 `build.py`（生成整站），再跑 `sync_projects.py`（把「关于作者」逐个塞进各项目并推送）。哪个项目要接、接在哪一页，写在 `projects.json`：

```json
{"repo": "YangYuT1127/media-compressor", "mode": "inject",
 "pages": ["app/static/index.html"], "blog_dir": "app/static"}
```

| mode | 做什么 |
| --- | --- |
| `inject` | 把 `snippet.html` 注入 `pages` 里每页的 `</body>` 前，并把 `blog-offline.html` 放进 `blog_dir`；页面里用 `<!-- YY-ABOUT:START -->…<!-- YY-ABOUT:END -->` 包住，**重跑只在这段里原地替换**，不碰你其它代码 |
| `blogfile` | 项目自带弹层（如 lan-collab 顶栏按钮 + iframe），只刷新它的博客文件 |
| `skip` | 完全不动（如 weather-push 没有网页） |

要点：

- **幂等**：内容没变就不提交，重复跑到天荒地老也不会堆空提交。
- **加新项目**：`projects.json` 加一条 → 跑一次 `sync.sh --push`，会自动 clone 到 `~/.cache/proj-repos/` 再改再推。
- **撤回**：`python3 sync_projects.py --only=仓库名 --remove --push` 能把注入的段和博客文件整体摘干净（实测移除→重新注入与原文件逐字节一致）。
- 只有 `snippet.html` 是注入源，它和 `dist/关于作者-片段.html` 内容一致，**改样式只改 `snippet.html`**。
- 注入的按钮用的是 `color: inherit` + `1px currentColor` 描边，深色 / 浅色页面都不突兀；弹层是深色磨砂，统一观感。
- 已接：`lan-collab`（自带弹层）、`media-compressor`（压缩工厂 Web UI 底部）、`exam-system`（5 个页面底部）；`weather-push` 无网页跳过。

> 注：`exam-system` 是二改自 @钟子序 的开源项目（页脚有原作者署名），给它加个人「关于作者」入口可能会让人误以为是原作者页。若不想要，跑 `python3 sync_projects.py --only=exam-system --remove --push` 即可摘掉。

## 图片压缩参数（离线版）

在 `build.py` 顶部 `SIZES`：

| 用途 | 宽 | 格式 | 体积 |
| --- | --- | --- | --- |
| 头像 `avatar` | 260 | JPEG q90 | ~11 KB |
| 首屏壁纸 `starry` | 1280 | JPEG q68 | ~200 KB |
| 二维码 `qr` | 400 | PNG 32 色 | ~25 KB |
| 卡片壁纸 `art` | 480 | JPEG q68 | ~35 KB/张 |

离线整站目前约 739 KB，图片合计约 480 KB，全部走 data URI，没有任何外部请求。
