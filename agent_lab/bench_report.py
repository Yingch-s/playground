"""Export a portable report from a private benchmark directory, using only standard Python."""
import argparse
import base64
import csv
import hashlib
import json
from pathlib import Path
import re
from datetime import date

from bench_stats import ARMS,KINDS,LABELS,LEVELS,REASONS,distribution,read,rows,summarize

CUTS={"planner":"策划","review":"规则检查","implement":"代码生成","package":"组包",
      "verify":"验证","repair":"修复","first_object":"回读第一个对象"}
FAULTS={"moon-garden":"花朵计分多加 1 分","moon-bay":"蓄力左边界漏判","star-post":"信箱顺序互换"}


def rounded(v,scale=1):
    return "—" if v is None else f"{v/scale:,.1f}"


def render(data):
    stats=data["stats"]
    pairs=stats["pairs"]
    actual=stats["actual"]
    n=len(data["rows"])
    def table_row(arm,label):
        s=stats[arm]
        return (f'| {label} | {s["external_pass"]}/{n} | {s["pass"]}/{n} | {100*s["pass"]/n:.1f}% | '
                f'{rounded(s["ms"]["mean"],1000)} | {rounded(s["ms"]["p95"],1000)} | '
                f'{rounded(s["tokens"]["mean"])} | {rounded(s["load_ms"]["mean"])} |')
    def reason(r):
        return REASONS[r["reason"]]
    lines=["# Playground 游戏生成基准测试","",
        f'{data["date"]} · {data["model"]} · {n} 个固定创意 · {data["parallel"]} 个并发任务',
        "","[离线交互报告](report.html) · [逐题 CSV](results.csv) · [完整指标 JSON](results.json) · [复跑说明](../../agent_lab/BENCHMARK.md)","",
        "## 主实验","",
        "| 方案 | 同一外测 | 最终通过 | 通过率 | 平均耗时（秒） | P95（秒） | 平均 tokens | 就绪均值（毫秒） |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        *[table_row(a,l) for a,l in zip(ARMS,LABELS)],"",
        "同一外测只比较候选脚本。最终通过还要求完整工作流自身放行。直接生成和策划初稿没有内部放行环节。","",
        f'- 策划组与直接生成组分别独立取样。策划组独有通过 {pairs["plan_gains"]} 题，直接生成组独有通过 {pairs["plan_losses"]} 题。',
        f'- 策划初稿和完整工作流共用同一份代码。加入内部验证和修复后，{pairs["rescued"]} 题从失败变为通过，{pairs["regressed"]} 题反向变化。触发修复 {pairs["attempted"]} 题，其中 {pairs["repair_pass"]} 题最终通过。',
        f'- 工作流累计尝试修复 {stats["workflow"]["repair_attempts"]} 轮，修复节点报告 {stats["workflow"]["repair_tokens"]:,} tokens，已包含在主实验用量中。',
        f'- 内部接受 {pairs["accepted"]} 题，其中 {pairs["false_pass"]} 题未通过独立规则检查。另有 {pairs["rejected_but_passed"]} 题内部未接受，但最后的候选通过外部检查。',
        f'- 主实验实际请求 {actual["calls"]} 次，已报告 {actual["reported_tokens"]:,} tokens，{actual["missing_usage"]} 次没有用量，{actual["unmatched_model"]} 次响应模型名未匹配。策划初稿的调用量已计入完整工作流，合计只计一次。',
        "","## 逐题结果","",
        "| 题目 | 操作 | 难度 | 直接生成 | 策划初稿 | 完整工作流 | 修复尝试 |",
        "| --- | --- | --- | --- | --- | --- | ---: |"]
    for row in data["rows"]:
        lines.append("| "+" | ".join([row["brief"].split("《")[1].split("》")[0]+" ("+row["name"]+")",KINDS[row["kind"]],LEVELS[row["level"]],
                      *[reason(row[a]) for a in ARMS],str(row["workflow"]["repairs"])])+" |")
    lines+=["","## 失败分布",""]
    for arm,label in zip(ARMS,LABELS):
        causes=[f"{REASONS[key]} {count} 题" for key,count in stats[arm]["reasons"].items()]
        lines.append(f'- {label}　'+("，".join(causes) if causes else "全部通过"))
    if data["timing"]:
        lines+=["","## 输入间隔复测","",
            "主实验严格使用预定义动作。补充实验在连续的点按、按键和紧随其后的判定前留出一个模拟帧，保留显式等待和重玩规则。只重放受影响脚本，其他题沿用原结果。工作流自身的接收决定不变。此项用于观察测试时机的影响，未计入主分数。",""]
        for arm,label in zip(ARMS,LABELS):
            changed=[r["name"] for r in data["rows"] if r[arm]["external"]!=r[arm]["paced_external"]]
            lines.append(f'- {label}　通过 {stats[arm]["paced"]}/{n}，外测归类改变的题目　{"、".join(changed) or "无"}。')
    if data.get("motion",{}).get("plus_one"):
        d=data["motion"]
        lines+=["",f'《云朵信使》内部测试的水平滑动要求至少 80 像素。同一路径实测桌面 {d["80"]["desktop"][0]}、模拟触屏 {d["80"]["touch"][0]:.8f}。保持代码和失败阈值不动，仅把两条路径的达标动作改成 81 像素，初稿内部判定从 {d["baseline"]} 变为 {d["plus_one"]}。此项只用于定位原因。']
        for key,title,axis,delta in (("grove","竹林小径","向上",81),("loom","织霞","向右",119)):
            if key in d:
                v=d[key]
                lines.append(f'- 《{title}》{axis}滑动实测桌面 {v["desktop"]}、模拟触屏 {v["touch"]:.8f}。把相关边界动作调整到 {delta} 像素，初稿内部判定从 {v["baseline"]} 变为 {v["offset"]}。')
    if data.get("original_suite"):
        lines+=["","## 评分勘误","",
            "《珊瑚礁》要求失败时保留此前 1 分。初始评分脚本在桌面与触屏两处均误设为 0，导致两份脚本被误判。只修正这一条逻辑断言，核对题集差异和两份脚本的 SHA-256 后重播。三组都改判通过。题面、操作和模型产物未改动，未重新生成。",
            "",f'勘误前题集 SHA-256　`{data["original_suite"]}`']
    if data["play_stats"]:
        lines+=["","## 主站游客加载","",
            "在本机 Chrome 新建无登录上下文，直接进入四款已发布作品的 Play 页。按导航开始至接收 iframe 就绪事件计时，并核对当前版本的清单、入口和脚本返回 200。此处包含 Next.js、资源服务与 MinIO。","",
            "| 设备 | 成功 | 平均（毫秒） | P50 | P95 |","| --- | ---: | ---: | ---: | ---: |"]
        for k,p in data["play_stats"].items():
            lines.append(f'| {"桌面" if k=="desktop" else "模拟手机"} | {p["n"]}/{p["total"]} | {rounded(p["mean"])} | {rounded(p["p50"])} | {rounded(p["p95"])} |')
    if data["faults"]:
        faults=data["faults"]
        lines+=["","## 独立故障实验","",
                "取三款已发布样例的副本，先验证原版，再分别引入一处已知错误。使用真实修复模型。修复成功只代表原有检查重新通过。此组未计入主实验。","",
                "| 注入错误 | 检出 | 复测 | 调用数 | 报告 tokens | 修复与验证（秒） |",
                "| --- | --- | --- | ---: | ---: | ---: |"]
        for f in faults:
            lines.append(f'| {FAULTS[f["name"]]} | {"是" if f["detected"] else "否"} | {"通过" if f["fixed"] else "未通过"} | {f["calls"]} | {f["reported_tokens"]} | {rounded(f["ms"],1000)} |')
    if data["recovery"]:
        recovered=data["recovery"]
        lines+=["","## 中断恢复","",
                f'在独立环境中通过 {sum(t["ok"] for t in recovered)}/{len(recovered)} 个中断点。固定模型响应，保留实际进程退出、30 秒租约、PostgreSQL、Chromium、对象写入和回读。下表时间包含等待认领和串行排队。',"",
                "| 中断位置 | 恢复 | 版本数 | 中断到完成（秒） |","| --- | --- | ---: | ---: |"]
        for t in recovered:
            lines.append(f'| {CUTS[t["cut"]]} | {"成功" if t["ok"] else "失败"} | {t["versions"]} | {rounded(t["ms"],1000)} |')
    lines+=["","## 统计边界","",
            "- 每题使用精确坐标、规则和得分的中文短局需求。桌面与模拟触屏都要经历开局、失败、重开和通关。固定测试序列独立于策划输出，未发给模型。全部题目进入分母。完整工作流还须被自身的验证器接受。",
            "- 直接生成计至脚本写入，策划初稿计至首次组包，完整工作流包含内部浏览器验证与最多两轮修复。三组均排除独立复测、主站排队、上传和发布。就绪时间为隔离 Chromium 从导航至确认 ready 的实时时钟首帧，资源由本地运行器提供，不能外推到公网用户。",
            "- P95 使用最近秩法。缺失的耗时或用量不按零值补齐，详见 JSON 各指标样本数。失败按首个主要原因归类。单题只抽取一对初稿，差异受随机性、服务负载和测试口径影响。结果不能代表所有开放创意或视觉质量。",
            "",f'题集与动作 SHA-256　`{data["suite"]}`',f'引擎摘要　`{data["engine"]}`',""]
    return "\n".join(lines)


def controls(path,fields):
    if not path:
        return []
    return [{k:x[k] for k in fields} for x in read(path)]


def screenshots(root,trials):
    """Only include the externally captured opening frames from the first five briefs."""
    images={}
    for row in trials[:5]:
        pair=[]
        for arm,folder in (("direct","direct"),("workflow","graph")):
            rev=row[arm]["revision"]
            if rev is None:
                break
            path=root/row["name"]/folder/"judge"/str(rev)
            if not (path/"live.png").exists():
                break
            report=read(path/"result.json")
            content=(path/"live.png").read_bytes()
            if (report["source_hash"]!=row[arm]["source_sha256"] or
                hashlib.sha256(content).hexdigest()!=report["frames"]["live"]["sha256"] or
                not content.startswith(b"\x89PNG\r\n\x1a\n")):
                raise ValueError("Opening image does not match the trial")
            pair.append("data:image/png;base64,"+base64.b64encode(content).decode("ascii"))
        if len(pair)==2:
            images[row["name"]]=pair
    return images


def export(root,out,stamp,*,faults=None,recovery=None,play=None,timing=False,partial=False,samples=None):
    trials=rows(root,partial=partial,timing=timing)
    if partial and out.name=="benchmark":
        raise ValueError("Partial output belongs in a preview directory")
    cfg=read(root/"manifest.json")
    if not re.fullmatch("[A-Za-z0-9._-]{1,60}",cfg["model"]):
        raise ValueError("Invalid public model name")
    data={"date":date.fromisoformat(stamp).isoformat(),"model":cfg["model"],"parallel":int(cfg["parallel"]),
          "suite":cfg["cases"],"engine":cfg["engine"],"partial":partial,
          "stats":summarize(trials),"rows":trials,
          "faults":controls(faults,["name","detected","fixed","calls","reported_tokens","ms","hashes"]),
          "recovery":controls(recovery,["cut","ok","ms","model_calls","versions"])}
    data["timing"]=timing
    data["original_suite"]=cfg.get("original_cases")
    data["play"]=controls(play,["profile","version","ms"])
    data["play_stats"]={}
    for device in ("desktop","mobile"):
        sample=[p["ms"] for p in data["play"] if p["profile"]==device]
        if sample:
            data["play_stats"][device]={**distribution(sample),"total":len(sample)}
    motion=root/"cloud/graph/motion/motion.json"
    if not motion.exists():
        motion=root/"motion.json"
    if motion.exists():
        data["motion"]=read(motion)
    out.mkdir(exist_ok=True,parents=True)
    (out/"results.json").write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    (out/"README.md").write_text(render(data),encoding="utf8")
    with (out/"results.csv").open("w",encoding="utf-8-sig",newline="") as f:
        fields=["name","kind","level","arm","ok","reason","external","paced_external","accepted","revision","repairs","repair_tokens","ms","model_ms",
                "tokens","reported_tokens","missing_usage","calls","judge_ms","load_ms","source_sha256"]
        output=csv.DictWriter(f,fieldnames=fields,extrasaction="ignore")
        output.writeheader()
        for r in trials:
            for a in ARMS:
                output.writerow({**r,"arm":a,**r[a]})
    labels={"kinds":KINDS,"levels":LEVELS,"cuts":CUTS,"faultsLabel":FAULTS,"reasons":REASONS}
    images=screenshots(samples,trials) if samples else {}
    payload=json.dumps({**data,**labels,"images":images},ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    template=Path(__file__).with_name("bench_template.html").read_text(encoding="utf8")
    (out/"report.html").write_text(template.replace("__DATA__",payload),encoding="utf8")
    print(f"Exported {len(trials)} paired trials.")


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root",type=Path)
    ap.add_argument("output",type=Path)
    ap.add_argument("--date",default=date.today().isoformat())
    ap.add_argument("--faults",type=Path)
    ap.add_argument("--recovery",type=Path)
    ap.add_argument("--play",type=Path)
    ap.add_argument("--samples",type=Path,help="include the visually reviewed first five comparison pairs from this run")
    ap.add_argument("--paced",action="store_true")
    ap.add_argument("--partial",action="store_true")
    args=ap.parse_args()
    export(args.root,args.output,args.date,faults=args.faults,recovery=args.recovery,play=args.play,timing=args.paced,partial=args.partial,samples=args.samples)
