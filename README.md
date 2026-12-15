# Playground

Playground 是一个浏览器游戏平台。游客打开首页就能玩九款游戏。创作者用文字和图片生成小游戏，试玩、修改，再提交给独立管理员审核。管理员通过后，游客才能看到这个版本。

[观看完整演示](docs/evidence/playground.mp4) · [无密钥复现](#无密钥复现演示) · [24 次修改实验](docs/editing/README.md) · [部署与恢复](docs/operations.md)

[实验对照](docs/validation/README.md) · [原始 20 题成绩](docs/benchmark/README.md) · [系统设计](docs/architecture.md) · [验证记录](docs/verification.md)

![游客打开新发布的星夜信使，按顺序点亮五朵花](docs/evidence/playground.gif)

动图和视频来自隔离演练。模型使用固定回包，浏览器脚本分别操作作者、管理员和游客，实际走过服务端校验、入库和发布流程。

想看生成质量如何变化，可下载仓库后打开[离线对照报告](docs/validation/report.html)。47 份冻结脚本可以[无密钥复测](agent_lab/BENCHMARK.md#冻结复测)。固定原脚本后，完整工作流从 17/20 提升至 19/20。两轮新采样中直接生成通过 37/40，策划初稿与完整工作流均通过 40/40，未触发自动修复。

## 系统如何工作

```mermaid
flowchart LR
    UI["Next.js<br/>发现、创作与维护"] -->|登录、进度、送审| API["FastAPI"]
    API --> DB[("PostgreSQL<br/>任务、额度、审核单、发布指针")]
    A["独立管理员"] -->|试玩候选版本、批准或退回| API
    DB <-->|认领、续租、提交| W["Worker · LangGraph<br/>策划、实现、修复"]
    W <-->|服务端调用| M["Responses API"]
    W <-->|操作与画面证据| R["断网 Chromium<br/>桌面与模拟触控"]
    W -->|校验后存储| S[("MinIO")]
    UI -->|隔离 iframe| C["独立资源服务"]
    C -->|检查版本与权限| DB
    C -->|清单与文件| S
```

审核单冻结送审版本、封面、公开资料和可见范围。批准时重新核对文件摘要，事务中切换发布指针。新版制作、撤回或退回期间，原版一直可玩。

## 本地启动

准备好 Docker 和支持 `env_file.format: raw` 的 Docker Compose，使用 Linux 容器。在包含 `compose.yaml` 的目录执行

```sh
docker compose up -d --build --wait
```

首次构建需要联网下载依赖并编译 MinIO，可能需要几分钟。初始化容器完成后以状态码 0 退出。PostgreSQL 和 MinIO 分别使用独立的 Docker 命名卷。

- [首页](http://127.0.0.1:3400/)展示已发布的游戏。
- [云端邮差](http://127.0.0.1:3400/play/sky-mail)支持方向键 ↑ ↓ 和拖动。收集 10 封信即获胜，撞到 3 次雷云则返航。按空格或点击暂停按钮可以暂停和继续。
- [月光花匠](http://127.0.0.1:3400/play/game-09c5c15dc9584bc5af8292c323c37ccb)按发光序号从左向右点亮五朵花。
- [星空邮局](http://127.0.0.1:3400/play/game-ac6e9462279c4c57884f9e36449c5ce0)按 2、1、3 依次点选明信片。插画在创作时上传。
- [月湾靠岸](http://127.0.0.1:3400/play/game-536633e2702f4dc298172d316d04d2a1)按住画面或空格约一秒后松开。第 45 至 75 帧松手靠岸得 3 分，过早或过晚则失败。
- 五款模型生成的短局游戏分别演示了[滑动放风筝](http://127.0.0.1:3400/play/kite)、[拖船绕礁](http://127.0.0.1:3400/play/river)、[竹林寻路](http://127.0.0.1:3400/play/grove)、[蓄力升空](http://127.0.0.1:3400/play/lift)和[珊瑚礁喂鱼](http://127.0.0.1:3400/play/reef)。脚本与[冻结样本](docs/validation/README.md)对应。
- [游戏元数据](http://127.0.0.1:3410/games/sky-mail)提供当前版本和清单路径。将 `manifest` 路径拼接到 `content_origin` 可查看文件大小及 SHA-256。建议使用支持 `*.localhost` 回环地址的浏览器。

游客游玩无需注册或模型密钥。默认端口与本地演示凭据见 [.env.example](.env.example)。需要修改时，在首次启动前复制为 `.env` 并编辑。三个宿主机端口均只绑定回环地址。演示凭据只用于本地隔离环境，请勿用于公网部署。

## 无密钥复现演示

先用 `docker compose down` 停止占用默认端口的本地项目。下面的演练项目使用独立数据卷、单独数据库和固定回包的 Worker，不会加载模型配置。请只在本地使用。

```sh
docker compose -p playground-walkthrough -f compose.yaml -f compose.walkthrough.yaml up -d --build --wait
docker compose -p playground-walkthrough -f compose.yaml -f compose.walkthrough.yaml exec api python provision.py first-admin
docker compose -p playground-walkthrough -f compose.yaml -f compose.walkthrough.yaml exec api python provision.py initial-credits --existing 5 --daily 5 --no-model-limit
```

1. 按提示为独立管理员输入一个未注册的测试邮箱和 20 至 128 位随机密码，设置额度时再次输入管理员邮箱。在普通窗口另注册一个创作者账号。
2. 在[创作工作室](http://127.0.0.1:3400/create)输入 **从左到右点亮五朵花，每朵加1分，通关得5分。** 可附一张有权使用的 PNG。第一版刻意多算 1 分，Chromium 实测触发修复。复验通过后按顺序点亮花朵，计分应为 5。
3. 填好署名、作品信息和操作提示，选择公开并提交。在另一个浏览器用管理员账号登录[发布审核](http://127.0.0.1:3400/admin)，试玩并批准。第三个未登录窗口可从首页打开《星夜信使》。
4. 作者可在「继续修改」输入 **把第一朵花的亮色改成薄荷绿。** 对比修改前后，游客仍能玩到已审核的一版。演练只支持这两条原文，包含末尾句号。自由创作请使用下面的常规项目。
5. 用 `docker compose -p playground-walkthrough -f compose.yaml -f compose.walkthrough.yaml down` 停止演练并保留数据。切回常规项目执行 `docker compose up -d --build --wait`。

## 可选的临时公网演示

保持本机 Docker 运行，在项目根目录用 Python 3.12 或更高版本执行下列命令。先阅读下方的边界说明。该脚本会启动一个独立的 `playground-demo` 项目，生成私有存储凭据并向公网开放演示首页和游戏资源。无须开放本机入站端口。

```sh
python scripts/tunnel.py start --build
python scripts/tunnel.py status
```

只分享输出中的 Playground 地址。游客可以直接游玩。演示站注册需要 `.secrets/demo-invite.txt` 中的邀请码，已有演示账号仍可登录。邀请码只发给受邀创作者，他们可以提交真实模型任务并送审。需在独立演示项目内配置管理员。模型配置仍从本机 `.env.model.local` 读取，避免使用敏感内容。请勿分享该文件和 `.secrets/demo.env`。

演示数据库和对象存储独立于本地开发站。停止公网访问用 `python scripts/tunnel.py stop`，此操作保留卷和凭据。下次运行 `python scripts/tunnel.py start` 会识别两条隧道的地址并更新网站和游戏来源。[Cloudflare Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) 每次新建都会分配随机地址。重启 Docker 或电脑后，请重新运行 start 并核对新地址。固定域名需要另行配置。

## 试用邮箱账号

1. 点击「开始创作」，切换到「注册」。使用新的测试邮箱和 8 至 128 个字符的专用测试密码。当前只校验邮箱格式，不发送邮件，也不验证邮箱归属。
2. 注册成功自动进入[创作工作室](http://127.0.0.1:3400/create)。输入创意，点击「保存草稿」后刷新。每个账号可保存一份文字草稿。
3. 从右上角头像退出。再次访问工作室会回到首页登录弹窗。用原邮箱和密码登录后可继续编辑。会话有效期为 7 天，演示时请始终使用同一个主机名。
4. 所有新账号均为普通创作者。服务端单独校验维护者权限，本地安装没有预设的管理密码。自动化测试使用独立临时账号验证权限。

## 生成并发布一个游戏

在常规项目先[创建独立管理员](#平台维护)，再注册作者账号。未设置管理员时仍可创作和保存草稿。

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
4. 在右侧试玩，填写公开署名、标题、简介、操作说明、标签，选择「公开」或「仅链接」并送审。管理员需使用另一个账号在维护台试玩候选版本，再批准或写明退回理由。作者在作品页查看进度、撤回或按建议修改。获批公开作品可从首页进入，仅链接作品通过作者生成的分享链接进入。分享链接可撤销或轮换，持有链接的人都可转发。

## 继续修改、重新生成和回退

试玩自己生成的游戏，在「继续修改」输入一句改动，例如「把成功区间加宽到第 45 帧至第 75 帧，其他保持不变」。工作室会读取选中版本的规则与代码交给模型，沿用原图，应用局部补丁。修改期间可以试玩原版，完成后可切换「本次修改」与「修改前」。每次修改单独生成草稿，发布前游客仍看到原版。样例是公开快照，没有导入账号，不能作为当前用户的修改来源。

遇到补丁格式错误或无法定位原代码时，工作室会显示原因并自动尝试纠正一次。若仍无法应用，系统会在调用预算内尝试让模型返回修改后的完整脚本，检查改动范围，再按原流程组包和试玩。自动纠正会消耗模型调用额度。任务最终失败时，可在「作品」打开失败记录，点击「重试修改」沿用原需求和来源版本。

可在「执行记录」检查策划、验收规则、代码变更、自动试玩、修复或恢复步骤。生成期间重启 Worker，约 30 秒内租约到期后，空闲 Worker 可认领原任务并从最近一次完成的节点继续。模型请求发出后、结果保存前中断，可能再次请求并计费。保留 PostgreSQL 和任务卷才能恢复。

从「作品」打开一个已完成的任务。点击「重新生成」，填写完整创意，可以保留原图、换图或移除图片。每次提交新建一个任务，使用完整创意重新生成，当前公开版本保持可玩。验证通过后打开「版本历史」，选择任意未隔离的版本，试玩后重新送审，审核通过才会切换。同一游戏的公开链接不变。若另一页面刚刚发布新版本，请刷新后再确认。

作品和工作室显示当前排队位置，按等待领取的任务排序。排队或生成中可点击「取消任务」并确认，之后用「重新开始」单独建一条任务。已发出的模型请求可能仍计费，失败或取消释放创作次数的预占。工作室的「视觉评审」会提示疑似文字越界、重叠、字号偏小或对比度不足，供试玩时复核。

工作室显示排队至当前或完成的总耗时，按步骤列出模型报告的 tokens。没有报告用量时不推算费用。每个账号同时最多一个活动任务，过去一小时累计 10 次失败或取消后暂缓新提交，每 24 小时最多上传 30 张图片。单任务最多 8 分钟、6 次模型请求、2 轮修复。上传中断后，若原始验证文件完整，可以只重试上传。

## 平台维护

在常规项目执行以下命令。第一条只允许创建独立首位管理员，终端提示输入未注册的地址和随机密码。第二条是可选的一次性示例，已有和未来注册账号每天各 5 次。初始未配额时不限每日次数。可以用 `--model-limit 100` 代替 `--no-model-limit` 限制全站每日模型请求数。

```sh
docker compose exec api python provision.py first-admin
docker compose exec api python provision.py initial-credits --existing 5 --daily 5 --no-model-limit
```

登录后从头像进入[平台维护](http://127.0.0.1:3400/admin)。需要给已有账号授权时，先核实账号控制权，再从维护台调整，或由部署操作员运行 `docker compose exec api python manage.py maintainer`。变更角色会注销该账号的旧会话，不能撤销最后一名管理员。

- 「发布审核」区分新作、更新和历史公开作品补审。审核员不能自审。作者提交新版或调整公开资料均需再审。
- 「额度管理」可调整每日额度、当日增减、暂停和模型总量。每天北京时间 00:00 更新额度，余量不累积。入队预占 1 次，交付可玩草稿结算 1 次。自动重试和修复不重复扣用户次数，每次模型请求都计入平台用量。
- 「生成任务」显示运行状态、耗时、用量、重试关系和失败步骤。管理员代重试单列，仅重传已验证的包不调用模型。
- 「游戏与文件」按版本回读对象，检查大小和 SHA-256。隔离在线版本会下架，解除隔离后需另行上架。隔离草稿不会下架公开版。用户作品只能恢复已审核、资料未变化的公开版本。
- 已登录的玩家可在游玩页举报当前版本。维护者在「内容举报」中核实并保留、隔离或下架。「操作记录」提供处理时间、目标和理由。

## 检查与停止

```sh
docker compose ps -a
docker compose logs init
docker compose exec -T api python -m unittest -v test_auth test_release test_quota
docker compose exec -T content python -m unittest -v test_contract
docker compose exec -T worker python -m unittest -v test_lab test_engine test_browser test_benchmark test_review test_budget
docker compose logs --tail 30 worker runner
docker compose down
```

[持续集成](.github/workflows/ci.yml)还会检查公开实验记录、九款游戏的桌面和移动视口加载，以及[多进程抢占与取消](agent_lab/BENCHMARK.md#多-worker-并发测试)。这些检查不需要模型密钥。

普通停止命令保留命名卷。再次启动会校验并补齐示例文件。相同游戏包复用同一版本和发布时间。

## 当前范围

《云端邮差》是原创预置游戏，三款来自真实创作后发布的版本快照，另五款从基准实验的原始策划初稿中选取。初始化在空卷写入文件和版本元信息，使用示例作者名，不复制账号、会话、任务表或密钥。已有创作者作品不会被初始化覆盖。生成支持横屏 960 × 540 的短局游戏和一张可选图片，支持点按、按住与松开、拖动、滑动以及键盘输入。内容安全依赖文字规则、文件校验、发布审核和人工核实举报，尚无图片语义识别。收藏保存在当前浏览器。详见[系统设计](docs/architecture.md)和[验证说明](docs/verification.md)。
