# Playground

Playground 是一个可在浏览器中运行的互动游戏平台。游客可以直接玩《云端邮差》，注册后可以提交创意和图片，查看真实生成进度，试玩后发布自己的小游戏。

## 本地启动

准备好 Docker 和支持 `env_file.format: raw` 的 Docker Compose，使用 Linux 容器。在包含 `compose.yaml` 的目录执行

```sh
docker compose up -d --build --wait
```

首次构建需要联网下载依赖并编译 MinIO，可能需要几分钟。初始化容器完成后以状态码 0 退出。PostgreSQL 和 MinIO 分别使用独立的 Docker 命名卷。

- [首页](http://127.0.0.1:3400/)展示已发布的游戏。
- [云端邮差](http://127.0.0.1:3400/play/sky-mail)支持方向键 ↑ ↓ 和拖动。收集 10 封信即获胜，撞到 3 次雷云则返航。按空格或点击暂停按钮可以暂停和继续。
- [游戏元数据](http://127.0.0.1:3410/games/sky-mail)提供当前版本和清单路径。将 `manifest` 路径拼接到 `content_origin` 可查看文件大小及 SHA-256。建议使用支持 `*.localhost` 回环地址的浏览器。

游客游玩无需注册或模型密钥。默认端口与本地演示凭据见 [.env.example](.env.example)。需要修改时，在首次启动前复制为 `.env` 并编辑。三个宿主机端口均只绑定回环地址。演示凭据只用于本地隔离环境，请勿用于公网部署。

## 试用邮箱账号

1. 点击「开始创作」，切换到「注册」。使用新的测试邮箱和 8 至 128 个字符的专用测试密码。当前只校验邮箱格式，不发送邮件，也不验证邮箱归属。
2. 注册成功自动进入[创作工作室](http://127.0.0.1:3400/create)。输入创意，点击「保存草稿」后刷新。每个账号可保存一份文字草稿。
3. 从右上角头像退出。再次访问工作室会回到首页登录弹窗。用原邮箱和密码登录后可继续编辑。会话有效期为 7 天，演示时请始终使用同一个主机名。
4. 所有新账号均为普通创作者。服务端单独校验维护者权限，本地安装没有预设的管理密码。自动化测试使用独立临时账号验证权限。

## 生成并发布一个游戏

生成需要兼容 Responses API 的模型。在 `compose.yaml` 同目录创建仅供本地使用的 `.env.model.local`，填写以下三项。使用原始值，不加引号。请勿将该文件复制到镜像或提交到仓库。

```dotenv
PLAYGROUND_MODEL_BASE_URL=https://example.com/v1
PLAYGROUND_MODEL=your-model
PLAYGROUND_MODEL_API_KEY=
```

只有 Worker 读取该文件。密钥更新后，等当前任务结束再执行 `docker compose up -d --no-deps --force-recreate worker`。默认要求 HTTPS。临时明文 HTTP 需要将本地 `PLAYGROUND_ALLOW_HTTP_FOR` 设为与基址完全相同的值。明文可能暴露密钥、创意文字和模型返回的代码。请只用专用测试凭据和无敏感信息的内容。未配置模型时可正常浏览、登录和游玩，生成任务会提示配置缺失。

1. 登录[创作工作室](http://127.0.0.1:3400/create)。可尝试「三张明信片排成一排，按 2、1、3 依次点选就赢，点错立即失败，开局展示邮戳顺序」。
2. 可选一张有权使用的 PNG、JPEG 或 WebP 静态图，最多 5 MiB、1200 万像素。例如 `api/sample/cover.png`。生成时图片会在本地转码并用在游戏里，模型只收到文字和绘制要求。发布后游戏使用的图片会公开。
3. 点击「生成游戏」。任务排队后可离开页面，在[作品](http://127.0.0.1:3400/create?library=1)中重新打开。工作室列出策划、代码、组包、浏览器验证、必要时的修复和保存结果。失败时可以重试，新任务会保留与原任务的关联。真实生成及重试可能产生模型费用。
4. 直接在右侧试玩，确认后点击「发布游戏」，填写标题、简介和标签。发布后打开游玩页。另开无痕窗口访问首页，在探索游戏中选择刚发布的作品。无需再调用模型。

## 检查与停止

```sh
docker compose ps -a
docker compose logs init
docker compose exec -T api python -m unittest -v test_auth
docker compose exec -T content python -m unittest -v test_contract
docker compose logs --tail 30 worker runner
docker compose down
```

普通停止命令保留命名卷。再次启动会校验并补齐示例文件。相同游戏包复用同一版本和发布时间。

## 当前范围

《云端邮差》是预置的原创 Phaser 游戏，作者名为示例数据。全新数据卷仅预置这一款。联调产生的两款作品保留在测试环境。生成范围为 960 × 540 的短局点按游戏，支持一张可选图片。每次生成独立作品。维护页仅提供只读统计。收藏仍保存在当前浏览器中。详见[系统设计](docs/architecture.md)和[验证说明](docs/verification.md)。
