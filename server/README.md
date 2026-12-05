# C11 多车辆远程看车服务 · 0.1.9

一个地址和端口支持多台车，每个账户对应一台车。车机和网页使用相同账户密码；画面、租约、通道和帧率按账户隔离。无人观看时车机仅查询需求，不上传图片。每通道仅保留最新 JPEG，不录像归档，重启清空。

服务器自定义创建账户及升级步骤见 [账户密码部署.md](../docs/DEPLOYMENT.md)。旧密钥 APK/发布器需要同步更新。车机“看车”页保存服务器地址、账户和密码；“查看远程看车地址”显示本地二维码和可复制 URL，例如 `http://服务器IP:8888/#account=car1`。二维码只带账户，扫码仍需密码。网页每次打开或刷新需登录。

## API

车端认证为 `Authorization: Basic base64(UTF-8账户:密码)`。网页 POST /api/login 提交 JSON account/password，成功返回随机 HttpOnly、SameSite=Strict 会话 Cookie（HTTPS 含 Secure），12 小时有效，绑定账户。

| 接口 | 行为 |
| --- | --- |
| GET /api/demand | 车端 Basic；该车观看需求，4 秒有效，含 upload/viewers/fps/channels |
| POST /api/publish | 车端 Basic；持续 chunked JPEG，Expect: 100-continue；无观看返回 409 |
| POST /api/frame/{0..3} | 车端 Basic；JPEG ≤1 MiB，仅接受正在观看的通道 |
| POST /api/watch | Cookie 或 Basic；heartbeat/leave，12 秒租约，FPS 1/3/5/10/15/20 |
| GET /api/stream/{channel}/{viewer} | Cookie 或 Basic；MJPEG，必须有当前会话有效租约 |
| GET /api/status、GET /api/frame/{0..3} | Cookie 或 Basic；仅本账户车辆，单帧超过 30 秒返回 404 |

拒绝 query 参数认证，不开放 CORS。登录/认证失败共享 IP 60 秒窗口，10 次失败后 429；密码验证每 IP 每分钟最多 20 次，全服务最多 60 次。已缓存有效车端认证不会被无关失败封禁。车端成功认证缓存最多 128 项、60 秒；长连接只认证一次，不逐帧哈希。失败记录最多 4096 项。

全服务最多 32 个连接、128 个浏览器会话，每车最多 128 个租约和四张 ≤1 MiB JPEG。读取超时 10 秒，拒绝的明确且有界请求体最多丢弃读取 1 秒。JPEG 仅校验起止标记。所有服务端认证状态重启失效。

保留现有 HTTP/IP 部署，HTTP 不加密账户密码和画面；HTTPS 支持 Caddy 或 --cert/--key。禁止关闭车端证书校验。自配代理不记录 Authorization、Cookie、登录正文。

验证：`python -m unittest discover -s tests -p 'test_*.py'`、`node tests/test_viewer.cjs`、`python tools/test_demand_integration.py`。

HTTPS Compose 的私网后端使用 --trust-proxy，仅信任 Caddy 设置的真实来源地址。不要对直接公网后端启用此选项。Caddy 对持续 /api/publish 不限制累计请求体，后端仍逐帧限制 1 MiB。重复登录回收本浏览器被替换的旧会话。

持续上传的应用层包为 4 字节大端长度（通道字节加JPEG的长度）+1字节通道+JPEG，独立于HTTP分块。代理重新分块不会改变图片边界。Docker 内存上限512MiB，用于多车辆缓存和有界上传缓冲。

服务器数字菜单：`sudo bash /opt/c11/server/install-car.sh` 安装后输入 `car`。支持新增、列表、改密、删除、服务状态及重启。Docker 安装时传 docker-http 或 docker-https。完整步骤见docs/DEPLOYMENT.md。
