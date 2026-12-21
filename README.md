# TypeRed — Markdown Reader & Editor 😊📖

[![GitHub Release](https://img.shields.io/github/v/release/JiaHuiRed/TypeRed?label=版本&color=blue&logo=github)](CHANGELOG.md)
[![平台](https://img.shields.io/badge/平台-Windows%2010%2F11-0078d7?logo=windows&logoColor=white)](README.md)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab?logo=python&logoColor=white)](README.md)
[![许可证](https://img.shields.io/badge/许可证-MIT-lightgrey)](LICENSE)

> 贫穷的我用来替代 Typora 的轻量级 Markdown 阅读器 ✨

---

## 📖 简介

TypeRed 是一个轻量级本地 Markdown 阅读 / 编辑器，基于 **PySide6 + QWebEngineView**，用 **mistune** 代替 `python-markdown` 实现 5-10x 渲染加速。

支持原生毛玻璃窗口（桌面壁纸穿透）、XMind 思维导图、5 种主题、分屏编辑、实时预览、语法高亮。

## ✨ 特色

- **毛玻璃窗口** — `WA_TranslucentBackground` 实现桌面壁纸穿透，标题栏/搜索栏/状态栏半透明
- **mistune 渲染引擎** — 原生 C 扩展加速，大文件渲染 5-10x 提升
- **XMind 思维导图** — 打开 `.xmind` 文件自动解析为 Markdown 渲染，支持 Zen JSON + 旧版 XML
- **5 种主题** — 默认 / 护眼 / 米黄 / 深蓝 / 夜间
- **自动目录** — h2-h4 级标题自动生成侧边栏 TOC，可拖拽调整宽度
- **代码高亮** — Pygments 语法高亮，跟随主题色
- **分屏编辑** — `Ctrl+E` 切换编辑模式，400ms 实时预览 + 同步滚动
- **格式快捷键** — 粗体/斜体/删除线/高亮/上下标/标题/列表
- **猫猫动画** — 打字时猫猫弹跳，空闲时 GIF 循环
- **Emoji 短代码** — `:smile:` → 😄、`:rocket:` → 🚀，完整 emoji 词汇表支持
- **智能排版** — `...` → …、`--` → —、`->` → → 等，代码块内不受影响
- **图片点击放大** — 全屏遮罩查看原图，ESC/点击关闭，毛玻璃背景
- **缩写支持** — `*[HTML]: ...` 语法自动转为 `<abbr>` 标签
- **任务列表** — 显示 `- [ ]` 和 `- [x]` 的完成状态
- **macOS 交通灯** — 红黄绿关闭/最小化/最大化按钮 + 无边框窗口缩放
- **多标签页** — 同时打开多个文件，标签页拖拽排序、红色圆点关闭
- **Ctrl+N 新建文件** — 快速创建空白 untitled 文件，自动进入编辑模式
- **常驻状态栏** — 始终显示行数、文件大小、词数、字符数，不再一闪而过

## 🖥️ 环境要求

| 项目 | 要求 |
|------|------|
| 操作系统 | Windows 10 / 11（64 位） |
| Python | 3.10 或更高 |
| Visual C++ | [Microsoft Visual C++ Redistributable](https://aka.ms/vs/17/release/vc_redist.x64.exe) |

> 如果报 `DLL load failed`，通常是缺少 VC++ Redistributable。

## 🚀 快捷使用

```bash
py -3.14 -m pip install -r requirements.txt
py -3.14 main.py                        # 打开应用
py -3.14 main.py path/to/file.md        # 直接打开文件
py -3.14 main.py path/to/file.xmind     # 打开思维导图
```

## 图片、链接与保存

- 点击图片或指向本地原图的链接即可放大，按 `Esc` 或点击遮罩关闭。拖入编辑器的图片会自动插入 Markdown 图片地址。
- 文档链接支持 `[查看章节](notes.md#第二章)`。用 `Alt+←` 和 `Alt+→` 返回或前进。网页链接交给默认浏览器，无法读取的本地附件只显示提示。
- 发现外部改写或删除时，TypeRed 会暂停写回原文件。要保留两份内容，先按 `Ctrl+Shift+S` 将草稿另存到新文件。要放弃本页修改，按 `Ctrl+R` 并确认重新加载。
- 长文按需加载。第一次搜索会补齐全文，搜索栏显示当前匹配位置和总数。

## 回归测试

安装上述依赖后，在仓库根目录运行 `py -3.14 -m unittest discover -s tests -v`。用例在临时目录下创建样本文档和独立设置，并使用 Qt 离屏窗口验证实际预览。

## 📦 打包 exe

```bash
build.bat
```

输出 `dist/TypeRed/TypeRed.exe`（目录版，目标机器无需 Python 环境）。构建依赖统一使用 Python 3.14：

```bat
py -3.14 -m pip install -r requirements.txt
build.bat
```

## ⌨️ 快捷键

| 快捷键 | 功能 |
|--------|------|
| `Ctrl+N` | 新建文件 |
| `Ctrl+O` | 打开文件 |
| `Ctrl+S` | 保存 |
| `Ctrl+Shift+S` | 另存为 |
| `Ctrl+R` | 重新加载文件 |
| `Ctrl+P` | 打印 |
| `Ctrl+Alt+P` | 导出 PDF |
| `Ctrl+Shift+E` | 导出 HTML |
| `Ctrl+E` | 切换编辑 / 阅读模式 |
| `Ctrl+T` | 循环切换主题 |
| `Ctrl+F` | 搜索 |
| `Ctrl+H` | 查找替换（编辑模式） |
| `Ctrl+Shift+T` | 插入表格 |
| `Alt+←` / `Alt+→` | 导航历史 |
| `Ctrl+1`~`Ctrl+6` | 标题 h1~h6 |
| `Ctrl+B` | 粗体 |
| `Ctrl+I` | 斜体 |
| `Ctrl+Alt+S` | 删除线 |
| `Ctrl+Shift+H` | 高亮 |
| `Ctrl+Shift+P` | 上标 |
| `Ctrl+Shift+B` | 下标 |
| `Ctrl+Shift+U` / `Ctrl+Shift+O` | 无序/有序列表 |
| `Tab` / `Shift+Tab` | 缩进 |

## 📜 版本历史
> 完整变更日志参见 [CHANGELOG.md](CHANGELOG.md)。

## 📏 版本规则

- 小改动：`0.0.x`（bug 修复、细节调整）
- 中改动：`0.x.0`（新功能、较大改动）
- 大改动：`x.0.0`（架构重构、重大更新）
