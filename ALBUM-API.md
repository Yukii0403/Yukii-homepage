# Yukii Album · 给照片墙与 Decorate

在 `album.html` 的界面脚本之前引入 `<script src="album-data.js"></script>`。该文件提供全局 `Album`，负责 HTTP、时间转换、提交重试。界面只持有当前视图和草稿。线上没有本机样例或 IndexedDB 回退。

| 操作 | HTTP | 返回值 |
| --- | --- | --- |
| `Album.list('guest', cursor)` | GET `/api/album/posts?group=guest&limit=24&cursor=…` | `{items, nextCursor}`。首次省略游标，末页为 null。group 可取 all、owner、guest，limit 取 1 到 60。 |
| `Album.tree()` | GET `/api/album/tree` | HTTP 返回 `{items}`，JS 直接返回数组。最多六条。最新纯留言优先，随后照片，空位补其他留言。 |
| `Album.get(id)` | GET `/api/album/posts/{id}` | 一条完整动态，隐藏或删除后为 404。 |
| `Album.random(lastId)` | GET `/api/album/random?exclude={id}` | 随机完整动态。首次省略 exclude。空库为 null，仅剩一条时允许重复。 |
| `Album.publish(draft)` | POST `/api/album/posts` | 201 和完整动态。只在 Promise 成功后清空表单、返回广场，再刷新树。 |
| 图片 | GET `/api/album/images/{photoId}/preview` 或 `/display` | WebP，最长边分别为 640 和 1920，不放大。按帖可见性读取，隐藏后为 404。 |

### 界面接入

```js
const page = await Album.list('all');
const p = page.items[0];
if (p) {
  label.textContent = p.by + ' · ' + p.date;
  if (p.preview) cover.src = p.preview;
  const detail = await Album.get(p.id);  // 点击时请求
  bodyText.textContent = detail.text;
  if (detail.photoCount) openGallery(detail.photos, detail.coverIndex);
}
```

```js
const saved = await Album.publish({
  by: nick.value, text: message.value, owner, // 来源为 Album.session()
  when: when.value + (clock.value ? 'T' + clock.value : ''),
  files: picked.map(item => item.file), coverIndex: selected
});
```

`files` 是按选择顺序排列的 File 数组。纯文字用空数组。失败时原样保留上述字段和 File 对象，显示捕获到的 `error.message`。用户主动放弃时调用 `Album.discard()`。相同草稿的网络重试沿用同一请求编号，重新打开页面后不保留编号。切换筛选时清空游标，忽略过期的列表响应。

### 完整动态示例

```json
{
  "id": "0123456789abcdef0123456789abcdef",
  "by": "匿名访客", "group": "guest", "text": "下雪了。\n晚安。",
  "createdAt": "2026-12-20T15:18:00.000000Z",
  "displayAt": "2026-12-20T15:15:00.000000Z",
  "date": "2026-12-20T15:15:00.000000Z",
  "photoCount": 1, "coverIndex": 0,
  "preview": "/api/album/images/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/preview",
  "photos": ["/api/album/images/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa/display"],
  "sizes": [{"width": 1200, "height": 900, "previewWidth": 640, "previewHeight": 480}]
}
```

列表和树沿用相同结构，`text` 最多 96 字，`photos` 只给预览地址。详情和发布结果给完整正文与展示图。纯文字的 `photos`、`sizes` 为空数组，`preview`、`coverIndex` 为 null。数组顺序始终不变，打开详情时定位到封面。所有用户内容用 textContent，正文保留换行。只信任服务端 group。

照片墙按 displayAt、createdAt、id 依次倒序，游标使用同一组字段。未填时 displayAt 等于服务器发布时间 createdAt。只填日期时按相册时区（UTC+8）当天零点排序，另带 displayDay 保存原始日历日期，各地查看都只显示当天日期。填入时分时按填写者的本地时间转 UTC 提交，按浏览者的本地时间显示。圣诞树继续按实际发布顺序选择挂件。

### 直接调用 HTTP

同源 multipart/form-data，浏览器自动设置 boundary 与 Origin。by 去两端空白后最多 20 字，text 最多 320 字。displayAt 可省略，接受 YYYY-MM-DD 或带时区的 ISO 8601 时间。重复 photos 最多六次，每张最多 10 MiB，静态 JPEG、PNG、WebP。coverIndex 为从零开始的整数，默认 0，无图时省略。只填署名、时间或空白内容会被拒绝。未登录时提交为 guest。只有已验证的站主会话才能发布为 owner，后端固定署名 Yukii，忽略外部传入的权限字段。

### 站主会话

- `GET /api/album/session` 返回 `{"owner":true}` 或 `{"owner":false}`。前端在提交时发送 `X-Album-Role` 表达当前界面预期的身份，若和实际会话不同则返回 409 并保留草稿。该请求头不用于授予权限。
- `/admin` 中的同源表单向 `POST /api/album/auth/github` 发起授权。GitHub 回调 `GET /api/album/auth/callback` 验证身份并设置会话后跳转到 `/album.html#decorate`。退出使用 `POST /api/album/auth/logout`。配置见 [相册运维](ALBUM.md#站主登录)。

每个新草稿生成独立的 `Idempotency-Key` 请求头（1 到 128 个英数、点、下划线、冒号或短横线）。重试原样复用该键和表单，内容变化请换键。省略键无法保证去重。错误返回 `{"detail":"中文说明"}`。常见状态为 403 来源不符、404 不可见、409 编号冲突、413 过大、422 内容不合法、429 过频、503 正忙或存储不可用、507 空间不足。
