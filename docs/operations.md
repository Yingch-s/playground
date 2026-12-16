# 邀请测试站运维手册

适用于一台 Linux 主机上的小规模 Compose 部署。上线前先验证隔离恢复。备份、服务凭据、模型密钥和邀请码都属于私有资料。示例中的主机名、密钥文件名和归档名需要按部署替换。

## 站点和模型

- 完整部署为玩家站、游戏资源和管理站分别配置 HTTPS 主机。将 `PLAYGROUND_WEB_ORIGIN`、`PLAYGROUND_GAME_ORIGIN`、`PLAYGROUND_ADMIN_ORIGIN` 显式传给 `api`、`content` 和 `admin`。邀请码通过 `PLAYGROUND_INVITE` 只传给 API。使用独立随机凭据，禁用示例密码，限制注册。HTTPS 站点缺少有效邀请码时 API 拒绝启动。
- 只在反向代理上公开三个站点。玩家站代理到本机 Web，由 Web 转发玩家 API。管理站单独代理至 `admin`。不要暴露数据库、存储、检查队列或内部 API。限制上传和登录请求速率。只有受信任的入口可以设置转发头。
- 资源源要允许 `/games/`、`/covers/`、`/engine/`、`/preview/`、`/review/`、`/shared/`，其余路径拒绝。仅转发读取资源需要的方法和请求头。清除 Cookie 与 Authorization，保留浏览器 Origin 以便 API 判断跨域。禁用带访问许可的访问日志和代理缓存，不覆盖资源服务的 CSP、CORS、Referrer-Policy 或缓存响应头。长期公开缓存只用于固定摘要的引擎。
- 仅 Worker 读取模型地址和密钥。默认要求 HTTPS。需要连接只提供 HTTP 的受信任测试服务时，须显式将本地 `PLAYGROUND_ALLOW_HTTP_FOR` 设为与 `PLAYGROUND_MODEL_BASE_URL` 相同的基址。这一例外只适用于指定服务，`PLAYGROUND_REQUIRE_HTTPS=1` 会关闭该例外。模型请求可能暴露凭据、创意和返回代码。仅使用专用临时密钥，并在工作室、帮助页和管理站保留传输风险提示。三个面向浏览器的来源仍须使用 HTTPS。
- 配置或密钥变更时先等待队列排空，重建 Worker 后检查管理站的最近心跳和传输模式。心跳仅能确认进程和配置。核验模型服务需要另行发起已授权的非敏感请求。
- 部署操作员在终端执行 [首位管理员初始化](../README.md#平台维护)。密码应通过受保护的终端或输入流传递。授权前核实真实操作人，平台当前不验证邮箱归属。管理员如需创作，另用普通账号登录玩家站。邀请码泄漏后轮换并检查注册记录。

## 独立管理站

默认开发站使用 [admin.localhost:3420](http://admin.localhost:3420/)。在公网部署时，另选专用管理域名。以下为现有生产 Compose 覆盖文件中的来源配置示例。每个地址均使用 HTTPS，省略路径、端口和尾部斜线。生产配置还要保留玩家站邀请制、受保护的服务凭据与现有端口限制。

```yaml
x-origins: &origins
  PLAYGROUND_WEB_ORIGIN: https://play.example.org
  PLAYGROUND_GAME_ORIGIN: https://games.example.org
  PLAYGROUND_ADMIN_ORIGIN: https://admin.example.org

services:
  api:
    environment:
      <<: *origins
      PLAYGROUND_INVITE: ${PLAYGROUND_INVITE:?set a private invite}
  content:
    environment: *origins
  admin:
    environment: *origins
  web:
    environment:
      PLAYGROUND_INVITE_ONLY: "1"
```

- 为管理站单独配置证书和代理规则，全部路径转发到 `127.0.0.1:3420`，保留外部 `Host` 及浏览器 `Origin`。禁止外部访问 `/health`，对 `/api/admin/auth/login` 限频，禁止缓存。管理站不需要模型密钥或注册邀请码。
- 首次升级先用 `init` 为会话表增加作用域。原会话只在玩家站按当前角色验证。管理员需要在新地址重新登录，最长会话时间为 8 小时。若要测试两端同时在线，分别使用创作者账号和管理员账号。
- 确认玩家站 `/admin` 和 `/api/admin/desk` 都返回 404，管理站匿名查询 `/api/admin/desk` 返回 401。登录后检查账号与权限、预算、审核列表和候选预览。管理站退出后，验证玩家站会话仍有效。
- 仅更新管理界面时，可单独构建并重建 `admin` 服务。数据库变更、资源访问规则或共用接口调整仍需协调各服务版本。
- [双隧道演示](../compose.tunnel.yaml)默认只提供玩家与资源入口。管理服务放在 `private-admin` 配置组中，宿主机端口已移除。要在该项目启用管理站，需在最后一层 Compose 覆盖文件中为管理服务绑定回环端口、为三个后端注入与当前演示匹配的来源并启用该配置组，再接入独立 HTTPS 代理。每次隧道变化后需重新核对三个来源。开发站和演示站使用独立数据库。

## 账号安全与站内反馈

1. 玩家从头像进入「账号设置 → 账号安全」，管理员在独立管理站进入「账号安全」。改密或退出其他设备都需要当前密码。完成后验证当前窗口仍能操作，另一个浏览器需要重新登录。先前签发的私有预览地址也应失效。
2. 注册和登录使用邮箱作为标识。平台不发验证邮件或找回链接，不凭邮箱、反馈内容或邀请码确认账号所有权。处理账号问题时不要索取密码、邀请码、会话、密钥或查询码。
3. 游客或登录用户从 `/help` 提交问题。管理员在 `/support` 的「用户反馈」回复。游客用查询码查阅，登录用户在「我的反馈」查看。回复只在站内展示。处理注销时另行核验身份与范围，回复不会删除账号或作品。游戏内容举报仍按版本单独处理。
4. 反向代理应保留 `Origin`、`X-Playground-Request` 和客户端附带的 `X-Playground-Account`。账号声明用于发现跨标签页切换造成的过期表单，不提供身份授权。不要在日志中保存反馈内容、查询码或请求体。快照含账号、反馈与作品数据，按私密资料保管。

## 切换版本

1. 保存当前代码、镜像标识、网关配置和凭据。用新目录构建应用镜像，当前服务继续运行。备份和恢复工具需使用同一版脚本。事先检查磁盘和内存。
2. 在独立项目恢复最近快照，先验证数据，再对副本执行两次 `init`。比对用户、版本、公开作品数和待补审数量。检查默认署名没有带出邮箱前缀。试验只读操作、审核权限及待审原版可玩。
3. 切换前短暂封闭写入入口，等待活动任务归零。在另一台受信任主机制作最后一次加密备份，确认完整。停止旧的业务进程，保留数据库、存储、命名卷和工作目录。
4. 在原项目运行 `docker compose run --rm -T --no-deps init`，使数据库具备新版结构。随后执行 `docker compose up -d --no-deps --no-build --wait api content runner worker web admin`。新部署先验证管理员角色和政策，必要时只执行一次初始额度命令。确认客户端只能通过版本检查与发布申请切换公开版。自动审批下，合规的申请会在同一次提交内生效。
5. 验证首页、三个来源的证书、游客加载、管理员登录、待审列表、原有审批方式和额度。确认公开封面与分享图响应正常。恢复写入后再备份。将补审留给独立管理员，退回历史补审会撤下当前公开作品。审核未经授权不能代为批准。
6. 遇到异常先保留写入限制和故障现场。构建阶段失败可继续使用原服务。迁移后优先修复新版本，必要时从经过校验的快照在新项目恢复，再切回确认过的只读入口。旧客户端和旧 API 不能承担新版审核写入。恢复旧快照前核对快照后产生的业务数据，避免覆盖已有卷。

## 加密快照

在独立操作机准备 Python 3.12 以上、OpenSSH 和 Docker Compose。命令从仓库根目录运行。示例使用 POSIX shell，Windows 也可以逐条执行 Python 命令并单独限制目录的访问权限。

```sh
python -m pip install "cryptography>=46,<50"
python -m unittest discover -s scripts -p test_recovery.py
umask 077
mkdir -p .secrets artifacts/backups
python scripts/recovery.py keygen --key .secrets/recovery.key
python scripts/recovery.py backup --project playground --file compose.yaml \
  --key .secrets/recovery.key --archive artifacts/backups/pilot-01.pgenc
python scripts/recovery.py verify --key .secrets/recovery.key \
  --archive artifacts/backups/pilot-01.pgenc
```

为同一站点首次生成密钥后妥善保管，丢失密钥无法恢复。每次选用新的归档名。保留多代备份并将解密密钥在独立的受控位置托管。不要把唯一副本与生产主机放在一起。可按试运行规模人工保留最近七份，验证新快照可恢复后再决定过期清理。仓库没有自动备份或清理服务。

异地备份使用已核对指纹的 SSH 主机。远端操作员需要在应用目录以 `sudo -n docker compose` 访问相应容器。工具不向远端传输解密密钥，不拉取环境文件。

```sh
python scripts/recovery.py backup --project playground \
  --remote operator@host.example --remote-dir /srv/example/playground \
  --identity .secrets/operator.key --known-hosts .secrets/known_hosts \
  --key .secrets/recovery.key --archive artifacts/backups/pilot-02.pgenc
```

快照从 PostgreSQL 只读事务导出一致性快照，按该快照执行 `pg_dump`，校验业务行摘要，读取被引用的对象、素材、任务与检查点文件。正在生成或等待的任务会阻止备份。归档使用 AES-256-GCM 认证加密，并记录各段 SHA-256。`verify` 检查归档本身，完整恢复才会回查数据库和对象。工具针对默认数据库名和小型数据集，整包在内存处理，明文上限 256 MiB。达到上限前需换用流式备份。不会保存暂时的登录会话、访问许可、限流计数和 Worker 心跳。业务账号、口令哈希、游戏内容和分享链接摘要应按私有数据保护。

## 在全新环境恢复

使用干净的同版代码、未被占用的端口、独立数据库和存储凭据，不放入模型配置。用 `restore-` 开头的新项目名。目标只能启动空的数据库和对象存储。使用默认 Compose，不附加公网入口。确认 MinIO 已就绪再恢复。

```sh
restore() { docker compose -p restore-check -f compose.yaml "$@"; }
restore build api content init web admin worker minio
restore up -d --no-deps --wait db minio
python scripts/recovery.py restore --project restore-check --file compose.yaml \
  --key .secrets/recovery.key --archive artifacts/backups/pilot-01.pgenc
restore up -d --no-build --wait api content web admin
restore ps
```

恢复工具校验业务表、对象和任务文件摘要，成功后才启动应用。演练项目不要启动正式 Worker。遇到半完成恢复时检查原因并换用新的空项目。复核后只清理明确属于本次演练的环境，勿在业务项目上删除卷。`docker compose down` 默认保留卷，带 `-v` 会删除数据。

## 端到端探测

```sh
python -m pip install playwright==1.60.0
python -m playwright install chromium
python scripts/probe.py --site http://127.0.0.1:3400 --games http://games.localhost:3411
python scripts/probe.py --site https://play.example.com --games https://games.example.com
```

有本机 Chrome 时可添加 `--chrome`。探测检查 DNS、连接、证书和剩余有效期、首页、游玩页、清单、引擎、脚本、游戏就绪信号与画布。默认在证书剩余不足 36 小时时报错。添加 `--simulate-resource-outage` 只在本次浏览器上下文阻断游戏资源，预期退出码为 1，不修改真实站点。没有真实模型调用。不同网络的线路情况仍需分开观测。

管理台的云服务余额由操作员手工核实和更新。创作次数、供应商模型请求与云主机费用是不同指标。全站不限模型请求时，控制邀请范围并查看每日实际使用，必要时可在维护台暂停新生成。
