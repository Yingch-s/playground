# Playground 验证记录

## 从创作到游客游玩

2026-12-15 在本地 Docker Compose 完成两次真实生成。两次都调用了 Responses API 的 `gpt-6.2-sol`，策划、实现各一次，首轮通过。未使用预置游戏脚本替代模型结果。模型服务仅提供的测试地址使用明文 HTTP，采用专用临时凭据与合成创意。图片在本地处理。

| 项目 | 月光花匠 | 星空邮局 |
| --- | --- | --- |
| 入口 | 服务端 HTTP 接口，纯文字 | Chrome 创作页面，文字与一张自有示例插画 |
| 排队至草稿就绪 | 118.5 秒 | 103.7 秒 |
| 网关报告的 tokens | 7,225 | 6,600 |
| 发布版本 | `8ba9ec61a0867940cec1` | `dd898e98111ce142b98c` |
| 校验的对象总数（含清单） | 7 | 8，含 `assets/player.png` |
| 游客实测 | [五朵花依次点亮，5 分通关](evidence/creation/core-win-5-mobile.png) | [按 2、1、3 依次点击，3 分寄送成功](evidence/creation/core-win-3-mobile.png) |

两次耗时来自任务表的创建与完成时间差。单次结果无法推断整体成功率、耗时分布或准确费用。新数据卷只预置《云端邮差》，本次生成作品保存在联调环境。

1. Chrome 实测邮箱注册自动登录，保存文字草稿、刷新、选择图片并发起创作。提交后刷新任务页，在另一个标签页从作品列表重新打开同一任务。已验证跨标签页退出、再次登录和退出。
2. [作者工作室截图](evidence/creation/core-preview.png)展示真实步骤和耗时。断网浏览器检查了素材请求与绘制，截图复核三张明信片都使用了上传插画。截图保留了当次界面，之后将不足一秒的步骤改为显示毫秒。
3. 发布前在独立访客上下文确认首页没有该草稿。通过发布弹窗确认元数据，在作者游玩页与[游客首页](evidence/creation/core-home.png)复核作品和版本。两款游戏均从游客首页进入，用 1440 × 900 的桌面鼠标和 390 × 844 的模拟触控分别触发失败、重玩、通关。竖屏文字偏小，未使用实体手机。
4. 服务端另行验证了拒绝虚假 PNG、SVG、跨作者图片和任务访问，匿名提交返回 401，重复同一创建请求只返回原任务，活动任务期间再提交返回 409。未预览和版本不符均拒绝发布，草稿公开路径返回 404。发布后重复提交返回原版本，预览和公开的清单逐字节一致，退出后原预览凭据返回 404。
5. 另用新数据卷、独立端口和无模型配置的 Worker 验证[失败与重试](evidence/creation/core-failure.png)。游客可玩预置游戏，生成明确失败，重试关联旧任务，两条记录可回看，首页没有新增作品。已清理该临时环境。本次未在主站人为触发代码自动修复。

### 复测方法

按 [README](../README.md) 启动，使用专用测试账号与图片。打开作品任务，核对 `GET /api/jobs/{id}` 的状态、步骤与版本。发布后用另一个无会话浏览器，从首页进入同一游戏，在网络面板核对公开的清单、脚本和图片路径。不要导出个人会话或包含私有预览凭据的网络记录。

```sh
docker compose exec -T api python -m unittest -v test_auth
docker compose exec -T content python -m unittest -v test_contract
docker compose logs --tail 30 worker runner
docker compose exec -T db psql -U playground -d playground -c "SELECT j.status, j.step, g.title, v.prefix, j.evidence->>'verdict' AS verdict, g.published_version_id = j.version_id AS same_version FROM generation_jobs j JOIN games g ON g.id=j.game_id JOIN game_versions v ON (v.game_id,v.id)=(j.game_id,j.version_id)"
```

本轮 Next.js 生产构建通过，账号与任务权限 7 项、公开游戏契约 3 项、独立工作流回归 7 项全部通过。独立回归命令为在项目根目录执行 `docker compose exec -T worker python -m unittest -v test_lab`。独立回归使用测试替身，不调用付费模型。任务权限测试使用独立的临时失败记录。

## 生成质量与恢复

集成前另行测试了蓄力靠岸、灯阵解谜、节拍切换和接橘子四款游戏。四个样本通过断网浏览器的胜负、控制和重玩测试。额外的 23 个边界检查均通过。审阅截图发现船帆遮挡文字，提供视觉反馈后模型修复一次，重新验证通过。

一次单独的故障注入把灯阵游戏可用步数从四步缩为三步，原有解法无法完成。验证节点据此请求修复并重新执行检查。该案例使用独立副本，主站联调的两个作品未触发修复。图检查点恢复仅在测试替身上验证，主站中断任务由作者重试。

## 邮箱账号与权限

2026-12-14 复用已有数据卷执行 `docker compose up -d --build --wait`。服务达到就绪状态，前端生产构建、TypeScript 检查及下列两套测试均通过。

```sh
docker compose exec -T api python -m unittest -v test_auth
docker compose exec -T content python -m unittest -v test_contract
```

| 测试 | 结果 |
| --- | --- |
| 注册与输入校验 | 邮箱格式、大小写重复、短密码、越权指定角色、密码错误和拒绝回显敏感输入均通过 |
| 会话生命周期 | 注册自动登录，换发、过期和退出后旧令牌失效，重复退出正常 |
| 草稿与角色 | 两个账号的草稿互相隔离，维护权限按数据库角色即时判定 |
| 页面权限 | 匿名请求工作室或维护页返回 307，普通账号进入工作室，直接请求维护接口返回 403 |
| 重新登录 | 保存草稿、退出、旧会话写入被拒、重新登录、连续两次读取原草稿均通过 |
| 来源检查与频率限制 | 跨来源、缺请求头的写入被拒，过于频繁的账号请求返回 429 |

账号测试 6 项通过，游戏资源回归 3 项通过。退出测试后数据库内临时账号为 0。测试通过服务间 HTTP 请求检查 Next.js 路由、受保护页面的服务端渲染、FastAPI 和 PostgreSQL。本阶段仅检查接口，后续浏览器验证见文首。

## 游客游玩验证

2026-12-14 在 Docker Desktop 的 Linux 容器中执行。以下结果对应《云端邮差》版本 `1df5783f1ed761830613`。改动游戏包后，版本号会随内容改变。

## 可重复的检查

在项目根目录执行

```sh
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T content python -m unittest -v test_contract
docker compose exec -T db psql -U playground -d playground -c "SELECT id,version,prefix,published_at FROM published_games;"
docker compose logs init
docker compose logs --tail 60 content
```

构建包括 Next.js 生产构建和 TypeScript 检查。重复执行启动命令后，数据库中仍然只有一条已发布游戏，当前版本及发布时间与启动前完全一致。初始化任务成功退出，回读了 10 个对象。

| 检查 | 实测结果 |
| --- | --- |
| test_01_published_game | 通过。列表、详情和数据库版本一致，逐文件核对网关响应、MinIO 内容、长度与 SHA-256 |
| test_02_unlisted_paths | 通过。不存在的游戏、清单之外的文件、未发布版本和已被替换的版本均返回 404 |
| test_03_missing_and_withdrawn | 通过。缺少信件贴图时返回 502，下架后列表、详情、脚本与封面均不可访问 |
| 游客发现页 | 搜索作者、搜索无结果、临时两条记录时切换精选、收藏后刷新及取消收藏均正常 |
| 桌面游玩 | 通过首页按钮或卡片进入。方向键能移动飞机，收信后计数从 0 变成 1。暂停、继续、重玩、刷新及全屏回退布局正常 |
| 手机尺寸 | 检查 390 × 844 和 384 × 844 的浏览器布局，点按起飞和暂停正常。在独立游戏入口确认拖动飞机上升。未在实体触屏设备上测试 |
| 资源故障 | 临时游戏缺少贴图时出现「游戏加载失败」，重试仍显示错误，可以返回首页，正常游戏保持可玩。检查结束后测试对象残留为 0 |

## 浏览器重现缺失资源

仅在本地测试环境执行以下命令。测试会临时向首页发布一个独立条目，省略 `assets/mail.svg`。在命令结束前打开终端打印的链接。90 秒后脚本移除自己的记录和文件。测试期间请保持进程运行。

```sh
docker compose exec -T content python test_contract.py --demo-missing
```

## 尚未覆盖

仍待验证预置游戏的完整通关、生产级审核与维护处置、并发负载、长任务异常中断恢复、实体手机与外部部署。

若再有一周，优先补齐 HTTPS、存储分权、处理异常游戏包和任务中断后的恢复。随后增加不同设备上的触控、字号与布局回归，补齐多种玩法和批量评测，最后用全新环境演练启动、录制与交付。
