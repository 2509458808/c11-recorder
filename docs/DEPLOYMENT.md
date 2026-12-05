# 服务器部署：Ubuntu 24.04 + systemd

服务器只需要 Python 标准库，不需要 Docker、数据库或 pip 依赖。推荐 Ubuntu 24.04，默认使用 HTTP 公网 IP、TCP 8888。车机和服务器需使用同一版账户密码及图片传输协议。

## 1. 获取源码

在 GitHub 建好仓库后，把下面的 YOUR_USERNAME/YOUR_REPOSITORY 替换成实际仓库地址：

```bash
sudo apt update
sudo apt install -y python3 git unzip
sudo git clone https://github.com/YOUR_USERNAME/YOUR_REPOSITORY.git /opt/c11
```

也可以解压公开源码包，再将解压目录内的文件放到 `/opt/c11`。必须能找到 `/opt/c11/server/main.py`，不要多套一层源码包目录。运行以下命令确认：

```bash
test -f /opt/c11/server/main.py
python3 --version
```

Python 建议 3.11 或更新版本。部署路径固定 `/opt/c11`；若改变路径，需要同步修改 service 的 WorkingDirectory、EnvironmentFile 和账户文件路径。

## 2. 创建账户目录和第一台车

```bash
sudo groupadd --system -f c11-recorder
sudo install -d -m 750 -o root -g c11-recorder /opt/c11/accounts
cd /opt/c11
```

下面这条命令单独执行，等待密码提示后输入密码，完成后再执行下一段命令。不要把后面的 shell 命令一起粘贴到密码输入中。

```bash
sudo python3 -m server.accounts create car1
```

car1 可改成自定义账户。账户允许 1–64 位字母、数字、下划线、连字符或点；密码 8–128 字符，可用中文、符号和空格。密码隐藏输入两次，原样保存其哈希，不裁剪空格。最多 64 台车，一个账户对应一台车，重复创建不会覆盖已有账户。

创建完成后设置权限。这一步必须完成，否则 systemd 的 DynamicUser 无法读取文件：

```bash
sudo chown root:c11-recorder /opt/c11/accounts /opt/c11/accounts/accounts.json
sudo chmod 750 /opt/c11/accounts
sudo chmod 640 /opt/c11/accounts/accounts.json
echo 'ACCOUNTS_FILE=/opt/c11/accounts/accounts.json' | sudo tee /opt/c11/server/.env >/dev/null
sudo chmod 600 /opt/c11/server/.env
```

## 3. 安装服务并启用开机启动

```bash
sudo cp /opt/c11/server/c11-recorder.service /etc/systemd/system/
sudo sed -i 's/--port 8080/--port 8888/' /etc/systemd/system/c11-recorder.service
sudo mkdir -p /etc/systemd/system/c11-recorder.service.d
sudo tee /etc/systemd/system/c11-recorder.service.d/permissions.conf >/dev/null <<'EOF'
[Service]
SupplementaryGroups=c11-recorder
EOF
sudo systemctl daemon-reload
sudo systemctl enable --now c11-recorder
sudo systemctl status c11-recorder --no-pager
```

应显示 `active (running)`。service 内含 `--http --host 0.0.0.0 --port 8888`，通过 DynamicUser 和附加组读取账户文件；不以 root 运行服务进程。

本机检查：

```bash
curl -fsS http://127.0.0.1:8888/ -o /dev/null
```

没有报错说明本机服务可访问。HTTP 不加密账户密码或图像；需要加密时使用后文 HTTPS 方式。

## 4. 开放端口并配置车机

在云平台安全组放行入站 TCP 8888。手机与车机来源地址不固定时可按实际需要开放公网来源。如果 Ubuntu 的 UFW 已启用，执行以下命令；不需要为了本项目新启用 UFW：

```bash
sudo ufw allow 8888/tcp
```

浏览器访问 `http://服务器公网IP:8888`，输入车辆账户和密码。车机“看车”页保存同一地址、账户、密码，开启允许远程看车并开始采集。“查看远程看车地址”生成只携带账户的二维码，手机扫码仍需输入密码。

只有有效网页观看租约时才上传画面；网页隐藏/关闭后停止，异常断网时依靠租约过期停止。账户密码验证、画面、通道和帧率需求按车辆隔离。服务器不保存历史录像。

## 5. 安装 car 数字面板

```bash
sudo bash /opt/c11/server/install-car.sh
car
```

以后在任意目录输入 car：

```text
1. 新增车辆账户
2. 查看车辆账户
3. 修改车辆密码
4. 删除车辆账户
5. 查看服务状态
6. 重启服务，使账户变更生效
0. 退出
```

列表显示所有账户名和总数，按回车返回。删除需再次输入账户名确认。新增、改密、删除后选择 6 重启，或执行 `sudo systemctl restart c11-recorder`。重启使全部会话失效并清空图片；多项修改可完成后统一重启。至少保留一个账户，否则当前版本的服务拒绝启动。

旧命令仍可使用：

```bash
cd /opt/c11
sudo python3 -m server.accounts list
sudo python3 -m server.accounts password car1
```

首次目录/文件设置为 root:c11-recorder、750/640 后，管理程序后续原子替换会保留现有属主、组和权限。不要同时运行多个账户修改命令。

## 6. 更新和备份

先备份账户文件、环境配置与本机服务配置。备份包含敏感认证数据，保存在服务器私有目录，不放入 GitHub：

```bash
sudo install -d -m 700 /root/c11-backup
sudo cp -a /opt/c11/accounts/accounts.json /root/c11-backup/
sudo cp -a /opt/c11/server/.env /root/c11-backup/
sudo cp -a /etc/systemd/system/c11-recorder.service /root/c11-backup/
```

Git 安装可在确认备份后更新代码：

```bash
sudo git -C /opt/c11 pull --ff-only
sudo systemctl restart c11-recorder
```

ZIP 更新覆盖源码时保留 `/opt/c11/accounts`、`server/.env` 和 `/etc/systemd/system` 的现有配置。端口以实际 service ExecStart 为准，升级不复制新的默认 service 覆盖已运行的 8888 配置。涉及认证或流协议升级时同步升级 APK 和本地发布器，浏览器强制刷新。

## 7. 故障排查

```bash
sudo systemctl status c11-recorder --no-pager
sudo journalctl -u c11-recorder -n 60 --no-pager -o cat
sudo ss -lntp 'sport = :8888'
```

| 现象 | 检查 |
| --- | --- |
| 502、服务自动重启 | 先看 journalctl 的 Traceback 最后一行，恢复后端后再检查代理 |
| PermissionError: accounts.json | 检查账户目录750、文件640、root:c11-recorder及SupplementaryGroups |
| FileNotFoundError | 检查 ACCOUNTS_FILE 和实际文件位置 |
| Create at least one vehicle account | 创建至少一个账户，再设置文件权限并重启 |
| Address already in use | 检查8888占用，避免前端代理和后端监听同一地址端口 |
| 401 | 账户密码不匹配，或浏览器其他标签页切换了账户 |
| 429 | 认证尝试过多，等待60秒；会话总量达到128时需等会话释放或运维重启 |
| 能登录但无画面 | 检查车机采集、远程开关、地址、账户密码，以及可见网页观看租约 |

权限错误修复：

```bash
sudo chown root:c11-recorder /opt/c11/accounts /opt/c11/accounts/accounts.json
sudo chmod 750 /opt/c11/accounts
sudo chmod 640 /opt/c11/accounts/accounts.json
sudo systemctl daemon-reload
sudo systemctl restart c11-recorder
```

## 8. HTTPS 与可选 Docker

不使用 Docker 时，可在后端前配置可信 HTTPS 反向代理，后端仅监听127.0.0.1。不要限制 `/api/publish` 整条请求的累计图片大小；后端逐张限制JPEG。代理不得缓冲整个持续上传请求。不要记录 Authorization、Cookie 或登录正文。

也可直接使用证书：`python3 -m server.main --accounts /你的账户文件 --host 0.0.0.0 --port 8443 --cert /证书/fullchain.pem --key /证书/privkey.pem`。证书私钥需给予服务进程必要的读取权限，并保持私密；此模式去掉 --http。

仓库保留 compose.http.yaml、compose.yaml 和 Caddyfile 作为可选方案。Docker HTTP 使用 ACCOUNTS_DIR 挂载账户目录、ACCOUNTS_GID匹配其组ID，RECORDER_PORT=8888。HTTPS Compose 不公开后端端口，使用 --trust-proxy 信任私网Caddy设置的真实来源地址。直接公网后端不要启用 --trust-proxy。
