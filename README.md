# TypeRed

**在 Windows 上读写本地 Markdown。** 打开一篇长文，按 `Ctrl+K` 找章节。想先翻到后面看看，就让左下角的小猫帮你记住这一段。

[0.9.1 更新日志](CHANGELOG.md) · [下载已发布版本](https://github.com/JiaHuiRed/TypeRed/releases) · [MIT 许可](LICENSE)

![TypeRed 首页，山景下方是最近打开的文档，左下角显示版本号](docs/home.png)

## 开始使用

下载 Windows 版后，解压整个目录，运行 `TypeRed.exe`。请保留同目录下的 `_internal` 文件夹。已发布版本与当前分支可能不同，下面也提供了从源码运行的方法。

- **读一篇文章**　把 `.md`、`.markdown`、`.mdown` 或 `.txt` 文件拖进窗口。侧栏显示二至四级标题。按 `F11` 隐藏界面，只留正文。
- **写一份笔记**　按 `Ctrl+N` 新建，或用 `Ctrl+E` 打开分屏。左边看预览，右边改原文。只想写字时切到「源码」，预览会暂停更新。
- **读一张思维导图**　打开 `.xmind`，按标题层级浏览内容。需要编辑时，按 `Ctrl+Shift+S` 另存为 Markdown，原导图保持不变。

## 在长文里来回走

按 `Ctrl+K`，输入章节名、文件名或路径的一部分。比如两个项目里都有 `README.md`，输入 `项目名 README` 就能缩小范围。用 ↑ ↓ 选择，Enter 跳转，Esc 取消。快速跳转只查当前大纲、已打开的标签和最近文件，不扫描磁盘。

**小猫可以帮你留一个回去的位置。** 点击小猫或按 `Ctrl+M` 标记当前段落，再点一次回到那里并消耗书签。右键可原地取消。已保存的 Markdown 和文本文件可以关掉再打开，最多记住 10 份文件。文件内容被外部程序改过，旧书签会失效。

底栏显示当前文件路径。长路径从中间省略，悬停查看全部，点击复制。顶栏的调色板可以切换五套配色、宋体阅读和小猫动画。关掉动画，书签依然可用。

![TypeRed 阅读更新日志，左侧是大纲和小猫，底栏显示文件路径与阅读进度](docs/reading.png)

## 常用快捷键

| 操作 | 快捷键 |
| --- | --- |
| 快速跳转、标记或返回 | `Ctrl+K`、`Ctrl+M` |
| 阅读与分屏切换、轮换三种视图 | `Ctrl+E`、`Ctrl+Shift+M` |
| 显示或隐藏侧栏、专注模式 | `Ctrl+\`、`F11` |
| 查找、编辑时替换、跳到源码行 | `Ctrl+F`、`Ctrl+H`、`Ctrl+G` |
| 下一个标签、上一个标签、关闭当前标签 | `Ctrl+Tab`、`Ctrl+Shift+Tab`、`Ctrl+W` |
| 回到上一份文档、前进 | `Alt+←`、`Alt+→` |
| 保存、另存为、重新加载 | `Ctrl+S`、`Ctrl+Shift+S`、`Ctrl+R` |
| 导出 HTML、导出 PDF、打印 | `Ctrl+Shift+E`、`Ctrl+Alt+P`、`Ctrl+P` |
| 切换主题、打开使用手册 | `Ctrl+T`、`F1` |

## 文件、草稿和分享

**保存。** 每个标签保留自己的撤销历史。编辑时，TypeRed 每 30 秒检查当前标签，自动保存已命名、可写且有改动的文件。写回原文件时沿用识别出的 UTF-8、UTF-8 BOM 或 GBK 编码和换行风格。磁盘内容发生变化时会暂停写回，先另存一份可保留自己的修改。

**找回草稿。** 编辑期间，未保存的正文和路径会暂存在本机应用数据目录的 `drafts` 文件夹中。异常退出后重新打开 TypeRed，核对找回的草稿，再手动保存。正常保存或明确放弃修改后，相应草稿会被清理。「更多」菜单可以清空最近记录和书签。

**带图分享。** 导出 HTML 时默认嵌入可读取的本地图片和链接指向的原图。分享前请检查图片内容，尤其是缩略图背后的原图。也可以选择保留图片链接。导出 PDF 或打印会排版整篇文档，无需手动滚到末尾。

## 从源码运行

Windows 10 / 11 上可用 Python 3.14 和 Python Launcher。在仓库根目录运行以下命令。

```powershell
py -3.14 -m pip install -r requirements.txt
py -3.14 main.py
```

也可运行 `py -3.14 main.py README.md` 直接打开文件。应用使用 PySide6、Mistune、Pygments 和 emoji。Pillow 与 PyInstaller 只用于构建。

```powershell
py -3.14 -m unittest discover -s tests -v
.\build.bat
```

打包结果在 `dist\TypeRed\`，入口是 `TypeRed.exe`。分发时保留整个目录。

---

> 贫穷的我用来替代 Typora 的轻量级 Markdown 阅读器 ✨

这是 Red 在早期 README 里写下的一句话。今天，TypeRed 也可以用来写作了。
