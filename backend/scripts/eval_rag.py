"""RAG 固定评估问题集跑分（验收项 R-04 / R-09）

独立执行检索与问答，统计三项指标：
- 检索命中率：8 道可回答题中，前 K 个候选含正确依据的题数 ÷ 8
- 有依据回答比例：8 道可回答题中，关键结论得到引用支持的题数 ÷ 8
- 无依据问题处理：2 道资料外问题是否明确说明资料不足、有无伪造引用

同时输出三种检索模式（hybrid / vector / keyword）的参数对比，用于说明检索参数影响。

用法（在 backend 目录下）：
    python eval_rag.py              # 检索 + 离线混合问答（不调用大模型，快）
    python eval_rag.py --online     # 额外跑在线 RAG（需 DASHSCOPE_API_KEY，较慢且产生费用）

输出：控制台表格 + eval/rag_eval_report.md
"""
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8010/api/v1"
HERE = Path(__file__).parent
# 评估集与报告位于 backend/eval/（与 scripts/ 平级），不能写成 scripts/eval/
EVAL_DIR = HERE.parent / "eval"
SET_FILE = EVAL_DIR / "rag_eval_set.json"
REPORT_FILE = EVAL_DIR / "rag_eval_report.md"

USERNAME = "admin"
PASSWORD = "admin123"


def _req(url: str, data: bytes | None = None, token: str | None = None, timeout: int = 60):
    req = urllib.request.Request(url, data=data)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def post(path, payload, token=None, timeout=60):
    return _req(BASE + path, json.dumps(payload).encode("utf-8"), token, timeout)


def get(path, token=None, timeout=60):
    return _req(BASE + path, None, token, timeout)


def login() -> str:
    r = post("/auth/login", {"username": USERNAME, "password": PASSWORD})
    return r["data"]["access_token"]


def is_oos(q: dict) -> bool:
    """是否「资料外」题目：唯一口径为 expect.out_of_scope，与 type 字段无关

    与后端 /agent/eval/run 保持同一判定，避免两处不一致导致统计错位。
    """
    return bool(q.get("expect", {}).get("out_of_scope"))


def matches(cand: dict, expect: dict) -> bool:
    """候选片段是否命中预期依据（按规程名 + 条号匹配）"""
    if expect.get("out_of_scope"):
        return False
    an = expect.get("article_no")
    sp = expect.get("spec")
    if an and an not in (cand.get("article_no") or ""):
        return False
    if sp and sp not in (cand.get("spec") or ""):
        return False
    return True


def run_search(question: str, token: str, **params) -> list[dict]:
    payload = {"question": question, **params}
    return post("/agent/search", payload, token).get("data", {}).get("candidates", [])


def run_hybrid(question: str, token: str) -> dict:
    return post("/agent/ask-hybrid", {"question": question, "top_k": 3}, token).get("data", {})


def main() -> int:
    do_online = "--online" in sys.argv
    if not SET_FILE.exists():
        print(f"评估集不存在：{SET_FILE}")
        return 1

    dataset = json.loads(SET_FILE.read_text(encoding="utf-8"))
    questions = dataset["questions"]
    top_k = dataset["meta"].get("top_k", 5)
    answerable = [q for q in questions if not is_oos(q)]
    oos = [q for q in questions if is_oos(q)]

    token = login()
    print(f"已登录，评估集共 {len(questions)} 题（可回答 {len(answerable)}，资料外 {len(oos)}），K={top_k}\n")

    rows = []
    vec_status = get("/agent/vector-status", token)["data"]

    for q in questions:
        cands = run_search(q["question"], token, top_k=top_k, mode="hybrid")
        hit = any(matches(c, q["expect"]) for c in cands)
        top1 = cands[0] if cands else None

        hy = run_hybrid(q["question"], token)
        cites = hy.get("citations", [])
        grounded = any(matches(c, q["expect"]) for c in cites)

        if is_oos(q):
            # 资料外：不应给出高置信引用
            no_fake = (not cites) or all((c.get("score") or 0) < 0.45 for c in cites)
            answer_txt = hy.get("answer", "")
            admitted = ("未检索到" in answer_txt) or (not cites)
            oos_ok = no_fake and admitted
        else:
            oos_ok = None

        rows.append({
            "id": q["id"], "type": q["type"], "out_of_scope": is_oos(q), "question": q["question"],
            "hit": hit, "grounded": grounded, "oos_ok": oos_ok,
            "top1": f"{top1.get('spec','')}{top1.get('article_no','')} ({top1.get('score')})" if top1 else "-",
            "confidence": hy.get("confidence"), "n_cites": len(cites),
            "expected": q.get("expected_basis", ""),
        })

    # ---- 参数对比：三种检索模式的命中率 ----
    compare = {}
    for mode in ("hybrid", "vector", "keyword"):
        hits = 0
        for q in answerable:
            cands = run_search(q["question"], token, top_k=top_k, mode=mode)
            if any(matches(c, q["expect"]) for c in cands):
                hits += 1
        compare[mode] = hits

    n_ans = len(answerable)
    # 仅统计可回答题；分子分母统一用 out_of_scope 标志，与 answerable 口径一致
    hit_rate = (sum(1 for r in rows if not r["out_of_scope"] and r["hit"]) / n_ans) if n_ans else 0
    grounded_rate = (
        sum(1 for r in rows if not r["out_of_scope"] and r["grounded"]) / n_ans if n_ans else 0
    )
    oos_ok_n = sum(1 for r in rows if r["out_of_scope"] and r["oos_ok"])

    print(f"{'#':<3}{'类型':<10}{'命中':<6}{'有依据':<8}{'置信':<8}Top1")
    for r in rows:
        print(f"{r['id']:<3}{r['type']:<10}{'√' if r['hit'] else '×':<6}"
              f"{'√' if r['grounded'] else '×':<8}{str(r['confidence']):<8}{r['top1']}")

    print("\n==== 汇总 ====")
    print(f"检索命中率      : {hit_rate:.0%}  ({int(hit_rate*n_ans)}/{n_ans})")
    print(f"有依据回答比例  : {grounded_rate:.0%}  ({int(grounded_rate*n_ans)}/{n_ans})")
    print(f"资料外问题处理  : {oos_ok_n}/{len(oos)} 题明确说明资料不足且未伪造引用")
    print(f"参数对比命中率  : " + "，".join(f"{m}={compare[m]}/{n_ans}" for m in compare))

    # ---- 报告 ----
    lines = [
        "# RAG 评估记录（固定问题集）",
        "",
        f"- 评估时间：{time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 向量模型：{vec_status.get('model')}（dim={vec_status.get('dim')}）",
        f"- 索引状态：条文 {vec_status.get('indexed')}/{vec_status.get('total')}，"
        f"资料片段 {vec_status.get('chunk_indexed')}/{vec_status.get('chunk_total')}",
        f"- 检索参数：K={top_k}，模式=hybrid（语义 0.55 / 关键词 0.45，语义阈值 0.30）",
        "",
        "## 逐题结果",
        "",
        "| # | 类型 | 问题 | 检索命中 | 有依据回答 | 置信度 | Top1 候选（分数） | 预期依据 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['id']} | {r['type']} | {r['question']} | {'✅' if r['hit'] else '❌'} | "
            f"{'✅' if r['grounded'] else '❌'} | {r['confidence']} | {r['top1']} | {r['expected']} |"
        )
    lines += [
        "",
        "## 汇总指标",
        "",
        f"- 检索命中率：**{hit_rate:.0%}**（目标 ≥75%）",
        f"- 有依据回答比例：**{grounded_rate:.0%}**（目标 ≥75%）",
        f"- 资料外问题处理：**{oos_ok_n}/{len(oos)}** 题明确说明资料不足，未伪造引用",
        "",
        "## 检索参数对比（同一问题集，仅改 mode）",
        "",
        "| 模式 | 命中题数 | 命中率 | 说明 |",
        "|---|---|---|---|",
    ]
    mode_desc = {
        "hybrid": "语义 0.55 + 关键词 0.45 融合，兼顾同义改写与精确术语",
        "vector": "纯语义向量，擅长同义改写，可能漏掉精确条号术语",
        "keyword": "纯关键词（二字切分 + 人工关键词），依赖字面重合",
    }
    for m in compare:
        lines.append(f"| {m} | {compare[m]}/{n_ans} | {compare[m]/n_ans:.0%} | {mode_desc[m]} |")
    lines += [
        "",
        "## 已知限制",
        "",
        "- 条文库为演示用节选（32 条），覆盖面有限，资料外问题会明确提示未检索到",
        "- 关键词打分基于中文二字切分，对长术语与别名的召回依赖语义向量补充",
        "- 语义阈值 0.30 用于过滤不可靠召回，过低会引入噪声、过高会漏召同义问法",
        "",
    ]
    REPORT_FILE.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n报告已写入：{REPORT_FILE}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
