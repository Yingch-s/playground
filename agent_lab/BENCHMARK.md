# 复跑游戏生成基准测试

[实测结果](../docs/benchmark/README.md) · [题集及独立操作序列](bench_cases.py) · [评分实现](bench_stats.py)

## 冻结复测

[对照报告](../docs/validation/README.md)保留原始实验、原脚本重放及两轮新的独立采样。只想核对判分时，下面的流程不发送模型请求。需要 Docker Compose 与本地 Python 3.12。首次构建镜像需要联网下载依赖。打分器和浏览器没有外网，也不需要数据库。请使用全新的项目名和导出目录。

```sh
docker compose -p pgreplay -f compose.yaml -f compose.replay.yaml build runner replay
docker compose -p pgreplay -f compose.yaml -f compose.replay.yaml run -T --name pg-cases replay
python -c "from pathlib import Path; Path('artifacts').mkdir(exist_ok=True)"
docker cp pg-cases:/app/artifacts/replay ./artifacts/replay
python agent_lab/bench_compare.py artifacts/replay artifacts/comparison
```

浏览器打开 `artifacts/comparison/report.html`。核对 [47 份输入](fixtures/games.json)、[原始成绩](../docs/benchmark/results.json)与导出文件的 SHA-256。程序按固定次序检查题目、修订号、脚本和内部路径，初稿和最终稿与原报告绑定。中间修订的摘要来自当时保存的评分文件。只读数据包包含游戏源码、必要的动作与分数、旧判定和摘要。执行代码只进入受限浏览器。

对 B 轮的注释误拦截可单独复验。下面的命令使用原脚本，输出摘要和首次失败的断言。它不改写实验成绩。

```sh
docker compose -p pgreplay -f compose.yaml -f compose.replay.yaml run --rm -T replay python bench_check.py kiln --probe /frozen/kiln-comment.js.txt
docker rm pg-cases
docker compose -p pgreplay -f compose.yaml -f compose.replay.yaml down -v
```

最后两条清理命令仅用于上述临时项目。重新生成两轮时，按下文从头运行两次并分别用新批次名，均执行严格外测和隔帧诊断。假设导出的两个原始批次目录为 `artifacts/repeat-a` 和 `artifacts/repeat-b`，通过以下命令合并。两轮须使用相同题集、模型、并发度和引擎，不能重复传入同一份结果。每轮完整保留失败和缺失用量。

```sh
python agent_lab/bench_compare.py artifacts/replay artifacts/combined --samples artifacts/repeat-a artifacts/repeat-b
python -m unittest discover -s agent_lab -p test_compare.py
```

## 实验设计

每道中文创意固定画布、操作、胜负和得分。点按、蓄力、拖动、键盘、滑动各四题。每题送出两次独立的生成任务，交替提交顺序，得到三种读数。

| 路径 | 截止点 | 通过条件 |
| --- | --- | --- |
| 直接生成 | 把原始创意和空策划交给同一个代码生成器，计至写出脚本 | 外部检查通过 |
| 策划后生成 | 读取工作流首次组包的代码，累加到此为止的节点耗时与调用 | 外部检查通过 |
| 验证与修复 | 沿用同一份策划初稿，内部验证，按需修复最多两轮 | 工作流接受且最后一版通过外部检查 |

三组共用运行时、浏览器和基础加载检查。外部测试单独编写操作与断言，模型和修复环节看不到这些路径。每组都要在桌面和模拟触控下演示失败、重开与获胜，检查得分、资源、运行时异常和帧变化。固定输入并不能穷举所有规则。测试使用本地隔离 Chromium，触屏模拟无法代表真机体验，自动检查也无法评价美术和乐趣。

[生成器](benchmark.py)记录任务结果及脚本。[外部测试](bench_check.py)重播每一版，按脚本摘要绑定判定。[报告器](bench_report.py)校验题集和结果，按题配对。主分数保留失败及中断。外测通过而内部拒绝的候选也计入工作流失败。用量仅累加直接生成和完整工作流，采用服务端返回的 total_tokens，不推算金额。生成耗时不含排队、外测、存储与发布。三组就绪时间均取外测浏览器实时模式。

## 从头运行

在项目根目录运行。需 Docker Compose、Linux 容器与本地 Python 3.12。默认命令只预览规模。按 [README](../README.md) 配置本地模型文件后，带 `--live` 或 `--live-repairs` 的命令才发出真实请求，可能计费。建议先用 `--count 2` 试跑，换批次时同时换运行名。20 题通常需要 20 次直接生成、20 次策划、20 次代码生成，另有按需修复和格式重试。每任务限时 480 秒。

```sh
docker compose -p pgbench15 build worker runner
docker compose -p pgbench15 up -d --no-deps runner
docker compose -p pgbench15 run --rm -T --no-deps worker python benchmark.py demo --count 20 --parallel 4
docker compose -p pgbench15 run --rm -T --no-deps worker python benchmark.py demo --count 20 --parallel 4 --live
```

独立项目只运行生成器和隔离浏览器。它不会向主站注册任务或发布游戏。遇到模型鉴权或限流拒绝时暂停派发后续任务。原进程停止后用相同命令加 `--resume` 继续，已完成的任务保留，中断的任务标为失败，不自动重新计费。

下一组命令在无模型凭据、无网络的评分容器中读取同一命名卷。使用其他项目名时将 `BENCH_JOBS_VOLUME` 设为对应的 jobs 卷名。首次评分按原始路径运行，第二次仅重放需要改变输入间隔的题。也可在首个 manifest 写入后用 `--follow` 等待生成。报告导出时使用全新目标目录，以免混入其他批次的文件。

```sh
docker compose -p pgjudge15 -f compose.yaml -f compose.benchmark.yaml build grader runner
docker compose -p pgjudge15 -f compose.yaml -f compose.benchmark.yaml up -d --no-deps runner
docker compose -p pgjudge15 -f compose.yaml -f compose.benchmark.yaml run --rm -T --no-deps grader python bench_check.py demo
docker compose -p pgjudge15 -f compose.yaml -f compose.benchmark.yaml run --name pg-export -T --no-deps grader python bench_check.py demo --paced
python -c "from pathlib import Path; Path('artifacts').mkdir(exist_ok=True)"
docker cp pg-export:/app/artifacts/agent-lab/bench/demo ./artifacts/demo
python agent_lab/bench_report.py artifacts/demo artifacts/report-demo --paced
python -m unittest discover -s agent_lab -p test_benchmark.py
```

打开 `artifacts/report-demo/report.html`。原始目录含未审核代码、截图和运行记录，留在本地。公开材料只选脱敏结果和经检查的截图。不同运行的模型采样、延迟和服务负载都会变化。题集指纹包含动作与断言，引擎摘要覆盖生成、编排、校验及运行时代码，未包含系统镜像。保留批次目录即可离线重算统计。历史勘误见实测报告，当前题集已包含更正。

## 多 Worker 并发测试

下面使用专用数据库、独立对象存储和固定的模型回复。启动三个进程同时调用实际的 Worker 认领、验证和保存逻辑。另用本地延迟回复测试取消后能否停止等待。脚本拒绝读取含有生成任务的数据库，也要求 Worker 不持有模型密钥。项目名须与常驻服务分开。

```sh
docker compose -p pgparallel -f compose.yaml -f compose.recovery.yaml up -d --build init runner
docker compose -p pgparallel -f compose.yaml -f compose.recovery.yaml run --build --rm -T worker python concurrency_check.py
docker compose -p pgparallel -f compose.yaml -f compose.recovery.yaml down -v
```

对已启动的普通站点，可使用安装了 Chrome 和 Playwright 的主机验证全部出厂游戏。每次新建未登录上下文，检查 manifest、入口和脚本响应及游戏的 ready 消息。测试仅覆盖页面就绪，操作和胜负在隔离浏览器中单独检查。

```sh
python agent_lab/bench_play.py visits.json --repeats 1 --all --check
```

## 三项独立对照

真实修复实验取三款样例的副本，验证原版后分别改动一处计分、顺序或蓄力边界。使用真实模型，仅按内部复测判断修复结果。独立项目内的示例目录只读。

```sh
docker compose -p pgfaults15 build worker runner
docker compose -p pgfaults15 up -d --no-deps runner
docker compose -p pgfaults15 run -T --no-deps --name pg-repairs -v ./api/examples:/examples:ro worker python bench_diagnostics.py demo --live-repairs
docker cp pg-repairs:/app/artifacts/agent-lab/bench/demo/faults/repairs.json ./artifacts/repairs.json
```

中断恢复实验使用固定响应和全新数据库，按七个中断点分别退出子进程。脚本检查租约回收、事件、模型调用计数、验证与单一版本。启动前确认项目名未占用。

```sh
docker compose -p pgrecovery15 -f compose.yaml -f compose.recovery.yaml up -d --build init runner
docker compose -p pgrecovery15 -f compose.yaml -f compose.recovery.yaml build worker
docker compose -p pgrecovery15 -f compose.yaml -f compose.recovery.yaml run -T --no-deps --name pg-replay worker python bench_diagnostics.py demo --recovery
docker cp pg-replay:/app/artifacts/agent-lab/bench/demo/recovery/recovery.json ./artifacts/recovery.json
```

游客加载实验需要本机 Chrome 和已启动的四款默认版本。每款每设备运行五次，每次使用新的浏览器上下文。网页端口有变动时加 `--port`。成功需收到当前游戏的就绪消息且加载指定版本的三份文件。若已替换默认版本，先检查 [版本映射](bench_play.py)。

```sh
python -m pip install playwright==1.60.0
python agent_lab/bench_play.py artifacts/play.json
python agent_lab/bench_report.py artifacts/demo artifacts/report-demo --paced --faults artifacts/repairs.json --recovery artifacts/recovery.json --play artifacts/play.json
```

另可在导出前用同一 grader 运行 `python bench_motion.py demo`，要求本批次已生成 cloud 的策划与初稿。它测量模拟触控位移，并只对匹配指定策划路径的候选做边界诊断，不替换主评分。

如要生成带开局对照图的离线报告，在检查前五题的两组 `judge/<版本>/live.png` 后，为报告命令加 `--samples artifacts/demo`。报告器核对脚本和截图摘要，再把图片嵌入 HTML。缺少成对图片的题目会跳过。

完成导出并检查结果后，可以移除本次创建的容器，用对应项目及相同 Compose 文件执行 `down`。如需清空临时卷，先确认项目名和备份，再为该临时项目加 `-v`。
