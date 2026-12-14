# 游客游玩验证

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

## 结果摘录

已移除客户端地址，临时记录的随机 ID 已替换为 `check-sample`。

```text
Verified 10 objects under games/sky-mail/1df5783f1ed761830613/
sky-mail|1df5783f1ed761830613|games/sky-mail/1df5783f1ed761830613/
GET /games/sky-mail/1df5783f1ed761830613/manifest.json 200 OK
GET /games/sky-mail/1df5783f1ed761830613/index.html 200 OK
GET /games/sky-mail/1df5783f1ed761830613/game.js 200 OK
GET /games/sky-mail/1df5783f1ed761830613/phaser.min.js 200 OK
GET /games/sky-mail/1df5783f1ed761830613/assets/mail.svg 200 OK
GET /games/sky-mail/1df5783f1ed761830613/assets/island.svg 200 OK
GET /games/sky-mail/1df5783f1ed761830613/assets/pilot.svg 200 OK
GET /games/sky-mail/1df5783f1ed761830613/assets/storm.svg 200 OK
GET /games/sky-mail/1df5783f1ed761830613/cover.png 200 OK
WARNING: asset unavailable key=games/check-sample/1df5783f1ed761830613/assets/mail.svg reason=NoSuchKey
GET /games/check-sample/1df5783f1ed761830613/assets/mail.svg 502 Bad Gateway

Ran 3 tests in 0.361s
OK
```

## 尚未覆盖

只验收了预置游戏的发布与游玩。未验证完整通关和失败结算、真实用户登录、创作任务、模型服务、管理员权限、外部部署或干净克隆交付。
