# Playground

Playground 是一个可在浏览器中运行的互动游戏平台。当前版本提供游客发现页、搜索、分类、浏览器本地收藏和独立游戏运行环境。玩家可以直接玩《云端邮差》。

## 本地启动

准备好 Docker 和 Docker Compose，使用 Linux 容器。在包含 `compose.yaml` 的目录执行

```sh
docker compose up -d --build --wait
```

首次构建需要联网下载依赖并编译 MinIO，可能需要几分钟。初始化容器完成后以状态码 0 退出。PostgreSQL 和 MinIO 分别使用独立的 Docker 命名卷。

- [首页](http://127.0.0.1:3400/)展示已发布的游戏。
- [云端邮差](http://127.0.0.1:3400/play/sky-mail)支持方向键 ↑ ↓ 和拖动。收集 10 封信即获胜，撞到 3 次雷云则返航。按空格或点击暂停按钮可以暂停和继续。
- [游戏元数据](http://127.0.0.1:3410/games/sky-mail)提供当前版本和清单路径。将 `manifest` 路径拼接到 `http://127.0.0.1:3411` 可查看文件大小及 SHA-256。

无需注册或模型密钥。默认端口与本地演示凭据见 [.env.example](.env.example)。需要修改时，在首次启动前复制为 `.env` 并编辑。三个宿主机端口均只绑定回环地址。演示凭据只用于本地隔离环境，请勿用于公网部署。

## 检查与停止

```sh
docker compose ps -a
docker compose logs init
docker compose exec -T content python -m unittest -v test_contract
docker compose logs --tail 30 content
docker compose down
```

普通停止命令保留命名卷。再次启动会校验并补齐示例文件。相同游戏包复用同一版本和发布时间。

## 当前范围

《云端邮差》是预置的原创 Phaser 游戏，作者名为示例数据。登录、创作、作品管理和平台维护功能尚未接入。收藏仅保存在当前浏览器中。详见[系统设计](docs/architecture.md)和[验证说明](docs/verification.md)。
