# Yukii Homepage ❄

一座冬日小站，放着一把小提琴、一列夜车和一棵可以挂留言的圣诞树。

[English](README.en.md) · [相册配置](ALBUM.md) · [接口说明](ALBUM-API.md)

<p align="center"><img src="assets/train.svg" width="640" alt="月光下的列车"></p>

## 逛一逛

直接用浏览器打开 `index.html` 可以预览四个页面。前端使用 HTML、CSS 和原生 JavaScript，无需打包。

- **Home**　点击唱片打开歌单，点每行的 ＋ 选择本地音频。播放时可以切换页面，点击琴身暂停或继续。页眉的冬青也能打开歌单。
- **About**　修改 `about.html` 的个人简介、联系栏和致谢占位符。两边的贴纸位置在 `about.css` 调整。
- **Blog**　复制 `blog.html` 中的 `article`，同步修改文章 ID 和链接，填写日期、标题、摘要和正文。列表按日期倒序排列，单篇文章可以直接链接。
- **Album**　点树身进入照片墙，点挂件读留言。静态预览带一张示例便签。启动后端即可发布动态和照片。

## 启动完整网站

在项目根目录使用 Python 3.12 创建虚拟环境。以下命令适用于 macOS 和 Linux。Windows PowerShell 请把第一行的 `python3` 换成 `py`，第二行换成 `.venv\Scripts\Activate.ps1`。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r album_backend/requirements.txt
python -m album_backend serve
```

打开 [本机首页](http://127.0.0.1:8000/)。启动时自动建表，默认使用 SQLite。访客发布无需登录，内容对所有访问者可见。站主登录需要单独配置。

## 换成自己的音乐

在 `index.html#music` 中可批量导入编号为 01 至 12 的音频与同名 LRC 文件。文件只在浏览器中处理，可取消勾选保存选项。修改 `playlist.js` 可自定义曲名、歌手和飘雪效果。若希望由服务器提供歌曲，只把可公开分发的 MP3 放入 `assets/music/`，并在歌单对应条目设置 `file` 文件名。重启后端使新文件生效。

## 关于这个版本

这是个人站的独立代码版本。简介和文章使用模板，插图使用 SVG，铃声由浏览器合成。仓库不包含原站文章、访客投稿、音乐录音、生产配置或第三方角色插图。页面上的 Yukii 是显示名称，站主身份由部署者的配置决定。

## 测试

```sh
python -m pip install -r album_backend/requirements-test.txt
python -m playwright install chromium
python -m pytest -q album_backend/tests
```

测试使用临时数据目录。已有 Chromium 时可用环境变量 `ALBUM_TEST_EXECUTABLE` 指定可执行文件，或设置 `ALBUM_TEST_BROWSER=chrome` 使用已安装的 Chrome。

## 许可证

本仓库的代码、文档和随附的示例插图采用 [MIT 许可证](LICENSE)。分发软件副本或其中的重要部分时，请保留版权声明和许可声明。

此授权不涵盖原站的个人文章、访客投稿或自行导入的音乐和照片。第三方依赖遵循各自的许可证。
