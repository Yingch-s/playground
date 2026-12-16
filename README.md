# Playground

写下玩法，让 AI 生成网页游戏。你可以边试玩边改规则，**发布后朋友点开链接就能玩。**

[![播放 Playground 短片《第五朵》。把一句话，变成一局游戏。时长 1 分钟](docs/media/playground-promo.jpg)](docs/media/playground-promo-720p.mp4)

[观看《第五朵》 · 01:00](docs/media/playground-promo-720p.mp4)　一张小飞机插画和一句话，变成朋友能玩的《星夜信使》。

短片使用预设模型回复，压缩了等待时间。你也可以跟着[示例项目](docs/guide.md#不接模型体验创作)试做这款游戏。

[本地启动](#本地启动) · [创作与发布](#生成并发布一个游戏) · [工作流](#系统如何工作) · [生成效果](#生成效果与成本)

## 本地启动

Docker 需使用 Linux 容器，Docker Compose 需支持 `env_file.format: raw`。在仓库根目录运行以下命令。

```sh
docker compose up -d --build --wait
```

首次构建需要联网下载依赖并编译 MinIO。启动后打开[玩家首页](http://127.0.0.1:3400/)，无需注册或配置模型。新环境有[九款游戏](docs/guide.md#九款示例游戏)，其中三款由创作者用真实模型生成并发布。

| 试玩 | 怎么玩 |
| --- | --- |
| [月光花匠](http://127.0.0.1:3400/play/game-09c5c15dc9584bc5af8292c323c37ccb) | 像短片里一样，从左到右点亮五朵花 |
| [星空邮局](http://127.0.0.1:3400/play/game-ac6e9462279c4c57884f9e36449c5ce0) | 按 2、1、3 的顺序点选明信片，画面使用创作者上传的插画 |
| [云端邮差](http://127.0.0.1:3400/play/sky-mail) | 用 ↑ ↓ 或拖动飞机躲开雷云，收集 10 封信 |

运行 `docker compose down` 可停止服务并保留数据。默认端口和演示凭据见 [.env.example](.env.example)，仅供本地使用。

## 生成并发布一个游戏

在 `compose.yaml` 旁新建 `.env.model.local`，填入兼容 Responses API 的服务配置。只有 Worker 读取这个文件，请勿提交密钥。

```dotenv
PLAYGROUND_MODEL_BASE_URL=https://example.com/v1
PLAYGROUND_MODEL=your-model
PLAYGROUND_MODEL_API_KEY=
```

如果服务已启动，等当前任务结束后运行 `docker compose up -d --no-deps --force-recreate worker`。生成、修改和重试可能产生模型费用。没有配置服务时，仍可正常游玩已有作品。

1. 登录[创作工作室](http://127.0.0.1:3400/create)，写下操作方式、目标和输赢条件。可附一张 PNG、JPEG 或 WebP。图片在本地处理，模型收到文字和图片用途。
2. 在「创作进度」查看策划、代码、组包、试玩和修复。完成后可以继续修改，或从历史版本另存草稿。
3. 试玩后选择封面、署名和可见范围。「公开展示」的作品通过审核后进入首页。「仅凭链接游玩」的作品由作者生成分享链接，可随时撤销。

### 平台维护

新部署默认人工审核。首次发布前，在常规项目里创建一位独立管理员。

```sh
docker compose exec api python provision.py first-admin
```

登录[管理站](http://admin.localhost:3420/)可试玩送审版本、调整额度、处理举报或开启自动审批。自动审批仍要求作者主动提交并通过版本、文本和文件校验。详见[管理站操作指南](docs/guide.md#平台维护)。

## 系统如何工作

```mermaid
flowchart LR
    P[策划玩法] --> G[生成代码] --> T{断网试玩}
    T -->|可修复| R[局部修复]
    R -->|最多两轮| T
    T -->|通过| D[私有草稿]
    D -->|送审通过| L[发布版本]
    classDef work fill:#def2ff,stroke:#4c8ac1,color:#102f52
    classDef test fill:#fff1db,stroke:#c88a39,color:#643800
    classDef live fill:#dcf9ee,stroke:#29947c,color:#104d40
    class P,G,D work
    class T,R test
    class L live
```

- **生成与验证**　Next.js 工作室向 FastAPI 提交任务。Python Worker 用 LangGraph 编排策划、实现和修复。隔离容器里的 Playwright 驱动 Chromium，检查操作、胜负、计分和重玩。浏览器通信故障单独处理，避免让模型改写正确的代码。
- **长代码修改**　[上下文压缩与版本记忆](docs/agent-context.md)保留当前要求和原版规则，按需读取代码片段。纯配色修改还会对照同一操作下的原版画面，检查改动是否可见。
- **版本与发布**　Worker 将通过验证的游戏包写入 MinIO 并回读校验。PostgreSQL 记录任务、版本和审核单。批准时核对文件摘要，再切换公开版本。因此你在改下一版时，朋友仍能玩到原版。
- **游客游玩**　玩家端读取[已发布版本的元数据](http://127.0.0.1:3410/games/sky-mail)，通过独立来源的受限 iframe 加载清单、脚本和素材。已经发布的游戏无需调用模型。

## 生成效果与成本

用同一组 20 个创意做了[两轮独立采样](docs/validation/README.md#两轮新采样)。每题都由外部测试检查操作、胜负、计分和重玩。完整工作流还需通过内部试玩。

| 生成方式 | 通过 | 平均耗时 | 平均 tokens |
| --- | ---: | ---: | ---: |
| 直接生成 | 37/40 | 91.7 秒 | 5,096 |
| 策划初稿 | 40/40 | 102.5 秒 | 6,596 |
| 完整工作流 | 40/40 | 108.3 秒 | 6,596 |

策划初稿取自完整工作流的第一次生成。两轮初稿都通过了测试，未触发修复。内部试玩平均多花 5.8 秒，没有增加模型用量。这组数据无法衡量自动修复的收益。

- [冻结复测](docs/validation/README.md#误判如何发生)保留了原来的 47 份脚本，只校准验证器。模拟触控曾把 80 像素传成 79.99999237，导致边界测试失败。校准后少误拒两题，最终通过数从 17/20 变为 19/20，独立外测始终为 19/20。
- [局部修改实验](docs/editing/README.md)在三款游戏上测试配色、难度、规则和输入。24 次修改均在首次返回后通过指定操作，两次出现文字对比度提示。

[原始实验](docs/benchmark/README.md) · [离线交互报告](docs/validation/report.html) · [无密钥复测命令](agent_lab/BENCHMARK.md#冻结复测)

## 开发与部署

[操作指南](docs/guide.md) · [系统设计](docs/architecture.md) · [Agent 工作流](docs/agent-workflow.md) · [部署与恢复](docs/operations.md)

[持续集成](.github/workflows/ci.yml)覆盖服务接口、浏览器试玩、版本发布和多 Worker 并发。按[测试指南](docs/guide.md#检查与停止)可在独立环境运行检查，无需模型密钥。
