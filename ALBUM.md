# Album 配置与维护

[返回首页](README.md) · [接口说明](ALBUM-API.md)

## 本机启动

按 README 安装依赖，运行 `python -m album_backend serve`。应用在本机回环地址监听 8000 端口，提供四个页面和 API。数据与代码分开保存。请勿用通用静态服务器公开项目根目录、数据库、媒体目录或备份。

需要自定义配置时，将 `.env.example` 复制为 `.env`。系统环境变量优先。项目根目录是相对路径的起点。

| 设置 | 用途 |
| --- | --- |
| ALBUM_DATA | 数据目录，默认 .album-data，正式运行时建议放在仓库外 |
| ALBUM_DATABASE_URL | 留空使用 SQLite，或指定 PostgreSQL 的 SQLAlchemy 连接地址 |
| ALBUM_ORIGINS | 允许写入的来源，包含协议和端口，多个值用逗号分隔 |
| ALBUM_WRITES_PER_MINUTE | 每个来源地址每分钟的写入尝试上限 |
| ALBUM_MAX_PIXELS | 单张图片最大像素数 |
| ALBUM_QUOTA_MIB / ALBUM_RESERVE_MIB | 图片总配额及磁盘保留空间 |

使用 PostgreSQL 时，请创建独立空库和有建表权限的角色。连接地址格式为 `postgresql+psycopg://user@localhost:5432/album`。启动会执行迁移，切换数据库不会自动搬运旧记录或图片。

## 站主登录

1. 为站点注册独立的 GitHub OAuth App。回调地址为站点根地址加 `/api/album/auth/callback`，例如 `http://127.0.0.1:8000/api/album/auth/callback`。
2. 在服务端配置 `ALBUM_GITHUB_CLIENT_ID`、`ALBUM_GITHUB_CLIENT_SECRET` 和 `ALBUM_GITHUB_OWNER_ID`。第三项是允许登录的 GitHub 账号数字 ID。缺少任意一项时，站主登录保持关闭。
3. 重启应用，访问同源的 `/admin` 登录。站主可发布署名动态、查看按日期和页面汇总的浏览次数，或退出登录。显示名默认为 Yukii，同名访客不会获得站主身份。

## 对外部署

访客默认可以匿名发布公开内容。开放前请确定审核和删除流程。使用 HTTPS 和单进程服务，将页面、管理入口和 API 保持同源。配置可信的代理、实际协议与 Host，并将站点来源写入 ALBUM_ORIGINS。本机 serve 命令忽略代理头。会话与限流计数保存在进程内，重启后清空。避免记录 OAuth 回调查询串。

上传表单总量上限 61 MiB，最多六张静态 JPEG、PNG 或 WebP 图片，单张最多 10 MiB。应用纠正方向，清除图片元数据，再保存预览图和展示图。隐藏动态后已被他人下载的副本仍可能存在。

## 管理与备份

在同一环境中执行管理命令。请将 POST_ID 换成实际编号。删除操作会移除记录和对应图片。

```sh
python -m album_backend publish --text "第一场雪"
python -m album_backend hide POST_ID
python -m album_backend restore POST_ID
python -m album_backend delete POST_ID
```

备份时先停止写入。SQLite 需完整复制数据目录，PostgreSQL 需配对备份数据库和同一时刻的 media 目录。在独立环境恢复副本后，运行 `python -m album_backend.verify_backup /path/to/restored-data`。PostgreSQL 另设 ALBUM_RESTORED_DATABASE_URL 并追加 `--postgres`。检查帖子、隐藏帖、图片数量与备份记录相符，确认 failed_photos 为零。核验命令不会自动创建备份。
