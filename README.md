# 微信表情包转发到丰声 Next

关注者给微信公众号发一张表情包，机器人把它转发到管理员指定的丰声 Next 群。支持静态图片和动态 GIF，默认对上传副本做适度压缩，原始下载文件在发送成功后清理。管理员配置一次目标群，关注者无需绑定。

> **请使用专用公众号和授权群聊。** 这个项目会处理私信里的普通照片，也可能将会话标为已读。请提前告知关注者图片的去向和可见范围。建议先用测试群验证。

## 工作流程

```mermaid
flowchart TD
    A[关注者发送图片或 GIF] --> B[公众号近期私信]
    B --> C[云端 Chrome 扩展轮巡会话]
    C --> D[按消息编号下载并去重]
    D --> E[处理上传副本并上传媒体]
    E --> F[应用机器人发送到指定群]
    F --> G{查询发送状态}
    G -->|SUCCESS| H[记录成功并删除下载副本]
    G -->|处理中| G
    G -->|失败或结果不明| I[保留文件供管理员核对]
    C -.可选登录检查.-> J{会话过期}
    J -->|确认过期| K[重启 Chrome 打开微信登录页]
    K --> L[机器人单聊发送登录二维码给管理员]
    L -->|微信扫码确认| B
```

云端浏览器负责接收图片，Python 服务通过钉钉 OpenAPI 发送。两个服务由 systemd 管理。日常运行无需个人电脑在线，无需登录 DWS，也不需要域名或公网 Web 端口。

## 1. 准备账号

### 微信公众号

1. 打开[微信公众平台](https://mp.weixin.qq.com/)，选择注册订阅号。个人主体按页面要求完成邮箱验证、管理员身份验证和账号设置。已有公众号可直接使用。
2. 用另一个微信号关注公众号，分别发送一张普通图片和一张动态表情。
3. 管理员进入「私信 → 近期私信」，确认图片可查看、动图可播放。后续在服务器的专用浏览器中扫码登录同一账号。

### 丰声 Next 机器人

在[钉钉开放平台](https://open.dingtalk.com/)选择对应组织，创建企业内部应用，添加机器人能力，配置可用范围并按组织要求发布生效。确认应用能上传媒体、发送群消息和查询发送状态，然后把机器人加入目标群。

| 安装提示 | 如何填写 |
| --- | --- |
| DINGTALK_APP_KEY | 应用的 AppKey 或 Client ID |
| DINGTALK_ROBOT_CODE | 机器人 RobotCode，与 AppKey 一致时可直接回车 |
| AppSecret | 应用密钥，终端隐藏输入 |
| DINGTALK_CONVERSATION_ID | 目标群的完整 openConversationId，保留末尾等号 |

如果不知道群 ID，请先在机器人配置中启用 Stream 消息接收。安装时可通过群内 @ 机器人获取，详见第 4 步。已有群 ID 的管理员可以跳过 Stream 配置。

## 2. 从 GitHub 安装

已验证的环境为 **Ubuntu 22.04 x86_64**，2 核、2 GiB 内存。建议预留至少 3 GiB 磁盘空间。需要可用的 Ubuntu 软件源（含 universe）、PyPI、GitHub、Chrome for Testing 下载源，以及微信和钉钉出站网络。

在服务器 SSH 终端或阿里云 Workbench 中执行。安装器会创建系统用户、安装桌面和 Python 依赖、注册两个服务。建议先检查源码再授予管理员权限。

```bash
sudo apt-get update
sudo apt-get install -y git python3 ca-certificates
git clone https://github.com/IR1SSS/Wechat-Meme-to-FengshengNext.git
cd Wechat-Meme-to-FengshengNext
python3 cloud/build.py
python3 wechat-next.pyz verify
sudo python3 wechat-next.pyz install
```

首次构建下载约 200 MB 的浏览器并校验 SHA-256。安装时按提示设置独立的 8 位随机 VNC 密码，确认保存。看到 `Sign in via noVNC` 时，**保持安装终端打开，先完成下一步**。

<details>
<summary>服务器无法下载 Chrome 时如何安装</summary>

在可联网的电脑上克隆同一仓库并运行 `python3 cloud/build.py`，将生成的 `wechat-next.pyz` 单独上传到服务器，再执行上面的 verify 和 install。也可以手动从 [Chrome for Testing](https://storage.googleapis.com/chrome-for-testing-public/159.0.8154.112/linux64/chrome-linux64.zip) 获取指定版本，放到项目的 `data/cloud-build/offline/chrome-linux64.zip` 后重新构建。安装阶段仍需系统和 Python 软件源。

</details>

## 3. 登录云端微信

在**自己的电脑**上另开一个终端，把下方账号和主机名换成允许 SSH 转发的登录信息。使用密钥时加上 `-i 私钥路径`。首次连接请核对服务器主机指纹。

```bash
ssh -N -L 127.0.0.1:6080:127.0.0.1:6080 username@server.example.com
```

1. 保持隧道打开，在本机浏览器访问 [noVNC](http://127.0.0.1:6080/vnc.html)，连接并输入 VNC 密码。安全组仅需允许管理来源访问 SSH，**请勿向公网开放 5900 或 6080**。
2. 在云端 Chrome 打开 [微信公众平台](https://mp.weixin.qq.com/)，扫码登录并进入「近期私信」。只保留一个私信标签，确认左下角轮巡已启动。
3. 等历史图片下载完成，再回到安装终端按回车。转发器只跳过首次启动前已写入的文件，之后补下载的旧图仍可能转发。

## 4. 配置目标群并验收

按提示输入应用参数。密钥仅在服务器上输入，配置保存到 `/etc/wechat-relay.env`，文件权限为 `0600`。

- **已知群 ID**：监听提示直接回车，粘贴完整群 ID。
- **未知群 ID**：监听提示输入 `y`，填写完整群名。看到 `STREAM_READY` 后，五分钟内在目标群从 @ 列表选中机器人并发送「测试」。核对输出的群 ID。若存在同名群，仅在目标群触发。

核对最终目标后输入 `y`。在项目目录执行以下命令。

```bash
sudo python3 wechat-next.pyz check
sudo python3 wechat-next.pyz logs
```

看到 `READY` 后，给公众号发一张新静态图和一张 GIF。确认群内能看到图片、GIF 能动，日志依次出现 `sending → pending → sent → deleted`。删除只针对服务器下载副本。按 Ctrl+C 退出日志，断开 SSH 或 noVNC 后服务继续运行。请保留云端 Chrome 和私信页。

## 5. 可选的登录过期提醒

确认机器人能在本组织内单聊管理员，核实管理员的钉钉 `userId`，有些组织的工号与这个值不同。登录码可以授权服务器上的浏览器，**只发给你本人控制的管理员账号**。请在可信设备上扫码，核对公众号和登录设备后再确认。丰声会保留单聊消息，二维码也会经过钉钉媒体接口。

已部署用户在服务器的仓库目录运行下列命令，无需重新下载 Chrome。新装用户也可以直接执行 `sudo python3 wechat-next.pyz login`。

```bash
git pull --ff-only
sudo python3 cloud/login_setup.py
sudo journalctl -fu wechat-login -n 20
```

按提示输入两次同一个 userId，保留开头的零，输入不会回显。接收人仅写入服务器的 `/etc/wechat-login.env`（root 可读写，0600）。再次执行可改接收人。安装时会重启一次云端桌面，保留浏览器资料、转发配置和去重记录。继续只留一个私信标签页。按 Ctrl+C 可退出日志。

- 登录检查会复用最近 30 秒成功拉取私信的结果，避免重复请求。网络错误不算过期。明确失效时需连续两次确认。已在线的浏览器跳回登录页时也会触发恢复。日志出现 `SESSION_EXPIRED` 后只重启 Chrome。
- 扩展只读取微信登录页的二维码图像。它通过 Chrome 本地通信和受限的 Unix 套接字交给 `wechat-login`，不写进下载目录，不经过表情包压缩，不发群。单聊和群聊共用机器人配置，轮换机器人密钥后请执行 `sudo systemctl restart wechat-login`。
- `QR_DM_ACCEPTED` 表示接口受理，请在丰声确认收到图片。扫码并在手机上确认后，扩展从公众号首页进入私信，恢复轮巡。看到 `INBOX_ONLINE` 后发一张表情验证整个流程。微信额外要求选择账号或验证时，通过原 SSH 隧道操作。
- 每次掉线最多尝试发送 3 次，前两次尝试后分别至少等 2 分钟和 5 分钟。同一张已受理的码不会重复发送。错过提醒时可执行 `sudo systemctl restart wechat-login` 等待新码，或通过云端桌面扫码。`LOGIN_NOTICE_ERROR` 时检查单聊权限、应用可见范围和 userId。
- 要停用提醒，执行 `sudo systemctl disable --now wechat-login`。浏览器和群转发仍可运行。重新启用用 `sudo systemctl enable --now wechat-login`。

### 云端扩展轮巡时间表

从 0.5.2 起，工作时段为北京时间周一至周五 09:30（含）至 19:00（不含），不区分法定节假日和调休。工作时段开始时会唤醒原本要等一小时的任务。

| 定时任务 | 工作时段 | 其余时间 |
| --- | ---: | ---: |
| 会话列表变化检查 | 30 秒 | 3600 秒 |
| 私信消息拉取 | 30 秒 | 3600 秒 |
| 全部与未读切换刷新 | 180 秒 | 3600 秒 |
| 登录页面状态检查 | 60 秒 | 3600 秒 |
| 登录有效性主动验证 | 300 秒 | 3600 秒 |
| 浏览器崩溃检测 | 60 秒 | 3600 秒 |
| 登录二维码状态检查 | 10 秒 | 3600 秒 |

非工作时段不主动重启浏览器或发送登录码。若私信页崩溃，连续两次失联后才刷新，非工作时段可能需要接近两小时。当前对话的页面变化仍可直接触发收图。首次加载、处理已发现的会话、完成筛选切换、图片下载和群转发不受定时间隔限制。

更新这张时间表请执行下方「已开启提醒时升级浏览器扩展」中的 `--upgrade` 命令。

### 仅更新登录恢复时段

登录恢复按北京时间周一至周五 09:30（含）至 19:00（不含）运行，不按节假日调休。其他时间仍接收在线状态，发现掉线会记录 `LOGIN_DEFERRED`，不请求重启、不授权截取二维码、不发送登录提醒。下一工作时段收到新的掉线报告后再重启并获取新码。期间手动登录成功会取消等待。正常收图和群转发全天运行。

已安装登录提醒的服务器可只更新 `wechat-login`，无需重启浏览器或群转发器。

```bash
git pull --ff-only &&
sudo install -m 0644 cloud/login_watch.py /opt/wechat-cloud/login_watch.py &&
sudo systemctl restart wechat-login
sudo journalctl -u wechat-login -n 5 --no-pager
```

### 已开启提醒时升级浏览器扩展

在仓库目录运行以下命令。保留管理员配置，只重启登录提醒服务和云端桌面，原群转发器继续运行。

```bash
git pull --ff-only && sudo python3 cloud/login_setup.py --upgrade
sudo journalctl -u wechat-login -n 20 --no-pager
```

`HOST_OK` 表示浏览器用户能调用本地程序并连接提醒服务。`BROWSER_CONNECTED` 表示扩展已从微信页面发来消息，进入私信页后应看到 `INBOX_ONLINE`。如果只有 `LOGIN_WATCH_READY`，请检查云端桌面是否有红色提醒。HOST 表示找不到本地程序，ORIGIN 表示扩展来源不匹配，SOCKET 表示提醒服务未连接。不要发送含登录码或网址参数的截图。

绿色“轮巡中”只代表页面正在检查会话。登录提醒使用独立通信通道，若同时出现红色提示，先保留登录状态。`NO_PORT` 或 `DISCONNECTED` 表示扩展后台通道未建立或断开，`PERMISSION` 表示本地通信权限未生效，`SOURCE` 表示来源校验未通过。等到 `BROWSER_CONNECTED` 和 `INBOX_ONLINE` 都出现后再测试退出与扫码恢复。

云端浏览器每次启动都直接打开微信公众平台，保留原有浏览器资料，不依赖恢复上一次的标签页。正常停止服务时会先通知 Chrome 退出，再关闭虚拟桌面。升级后如果微信要求扫码，请在手机上确认。

云端浏览器专用于接收。空回复框获得焦点时仍轮巡。手动操作后暂停 15 秒，可见弹窗或未发出的回复草稿会延长暂停，悬浮按钮会显示具体原因。

## 图片兼容与画质

当前使用企业机器人图片消息 `sampleImageMsg`。丰声是否显示「存到表情」由客户端决定。压缩只改变上传文件，不改变消息类型，不能保证所有图片都可收藏。

- **静态图**按比例缩到长边最多 280 像素，不放大，统一为 PNG。超过 32 KiB 时尝试调色板优化。转换 JPEG 后体积可能增大。
- **GIF 优先保留全部帧**。长边不超过 280 像素且体积不超过 512 KiB（524,288 字节）时原样发送。其余先等比缩放、共享调色板并压缩帧间差异。全帧结果仍超过 512 KiB 才逐档合并短帧，达到目标即停止。保留总播放时长和循环设置，长边不会主动缩到 160 像素以下。若所有档位仍超出目标，使用体积最小的可用版本。
- **以上为软目标**，并非平台限制。异常、超出解码预算时发送原件。重新编码时 `gif_frames` 显示处理前后的帧数，`over_budget` 表示仍超出目标。日志中的 `sticker` 显示输入输出字节数和输出分辨率，`original_fallback` 表示回退。原下载文件一直保留到发送状态为 SUCCESS。
- **关闭处理**可在 `/etc/wechat-relay.env` 增加或修改一行 `STICKER_COMPRESS=0`，保存并执行 `sudo systemctl restart wechat-relay`。改为 1 可以恢复。

### 已部署时仅升级转发器

在最新源码目录中执行下列命令。升级器检查现有服务，安装 Pillow，运行离线自检，备份旧脚本到 `/opt/wechat-relay/ding_relay.py.previous`，再重启转发器。浏览器、登录、目标群配置和数据库均保留。建议在没有图片正在发送时操作。

```bash
sudo python3 cloud/upgrade_relay.py
sudo journalctl -u wechat-relay -n 15 --no-pager
```

也可以在本机执行 `python3 cloud/upgrade_relay.py --bundle`，只上传生成的 `wechat-relay-update.pyz`，在服务器执行 `sudo python3 wechat-relay-update.pyz`。首次升级仍需访问 Python 包源。

## 日常维护

| 任务 | 命令 |
| --- | --- |
| 更换群或轮换密钥 | `sudo python3 wechat-next.pyz configure` |
| 查看开机自启状态 | `systemctl is-enabled wechat-cloud wechat-relay` |
| 查看运行状态 | `systemctl is-active wechat-cloud wechat-relay` |
| 检查浏览器日志 | `sudo journalctl -u wechat-cloud -n 40 --no-pager` |
| 检查转发日志 | `sudo journalctl -u wechat-relay -n 40 --no-pager` |
| 查看图片占用 | `sudo du -sh /var/lib/wechat-cloud/Downloads/WeChat-GIF` |
| 暂停或恢复转发 | `sudo systemctl stop wechat-relay` 或 `sudo systemctl start wechat-relay` |

**升级**时在仓库目录执行下列命令。升级会重启浏览器和转发器，保留现有配置、浏览器档案与消息记录。升级后检查微信登录状态。

```bash
git pull --ff-only
python3 cloud/build.py
python3 wechat-next.pyz verify
sudo python3 wechat-next.pyz install
```

### 常见问题

- **私信页显示 Aw, Snap! 或 SIGSEGV**。扩展后台按上方时间表检查专用私信标签页。若 Chrome 仍能识别该标签页且连续两次没收到页面脚本回应，后台会请求刷新这一页。半小时最多三次。正常暂停轮巡不会触发刷新。登录检查复用最近 30 秒成功解析私信列表的结果。页面无响应和登录失效分别处理，登录恢复时段不变。
- **如何核对刷新**。在已配置登录提醒的服务器上查看 `journalctl -u wechat-login --since "24 hours ago" --no-pager`。`TAB_RELOAD` 代表已请求刷新，`TAB_LIMIT` 代表已触发频率限制，`TAB_ERROR` 代表后台检查异常。检查随后是否出现 `BROWSER_CONNECTED`。这些日志不能单独证明崩溃原因。不要公开含登录参数的地址栏或完整崩溃转储。

- **服务正常但没有新图片**：通过 SSH 隧道查看微信登录状态、私信页面和轮巡开关。会话过期需要重新扫码。页面布局变化可能影响扩展，服务状态无法证明微信仍在线。
- **文件一直留在下载目录**：上传失败会退避重试。已取得回执的任务会继续查询。发送超时或最终失败时保留文件，先核对群内结果，避免重复发送。历史文件及未完成下载也会保留。
- **重启与切群**：转发器使用 SQLite 保存进度。请保留 `/var/lib/wechat-relay/relay.db` 和 `/var/lib/wechat-cloud/profile`。暂停期间收到的图可能在恢复后补发。已有旧目标记录的任务不会自动改投新群。
- **隐私与凭证**：不要公开密钥、登录票据、浏览器档案、原始私信或数据库。日志和截图分享前请脱敏。如密钥泄露，请在开放平台轮换并重新配置。

## 开发与测试

扩展源码位于 `cloud/extension/`，构建入口为 `cloud/build.py`。转发和群查询分别由 `ding_relay.py`、`ding_probe.py` 实现。测试使用合成图片、模拟回调和临时数据库，无需微信账号或机器人密钥。

安装 Python 3.10、Node.js 24 和 npm 后，在项目根目录执行。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
npm ci --prefix tests
python3 cloud/build.py
.venv/bin/python -m pytest -q tests
```
