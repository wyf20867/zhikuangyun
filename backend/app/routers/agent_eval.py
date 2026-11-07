"""RAG 评估问题集跑分（验收项 R-09，含 1.7.3/1.7.4/1.7.5 机器规则与运行管理）

把 scripts/eval_rag.py 的评估能力搬进 HTTP 接口，供前端「评估用例 / 运行记录」双 Tab 使用：
- 评估用例：从数据库 t_eval_case 读取，支持新增 / 编辑 / 删除 / 启停 / 单条运行；
            首次访问自动从 backend/eval/rag_eval_set.json 播种，之后以数据库为准
- 检索命中率：可回答题的前 K 个候选里是否含预期依据（Recall@K）
- 有依据回答比例：最终回答的引用是否覆盖预期依据（最低来源要求 min_sources）
- 资料外问题处理：是否明确说明资料不足、有无伪造引用
- 参数对比：同一问题集在 hybrid / vector / keyword 三种模式下的命中数
- 机器规则矩阵（11 条）：引用合规 / 防编造 / 禁止表述等质量门禁（1.7 文档要求）
- 运行快照与历史：每次跑批冻结 kb_snapshot，保留最近 100 次可对比、可重跑（1.7.3）
- 双轨人工评价：机器规则 + 人工「认可/需改进」（1.7.4）

评估只做本地检索与离线混合问答，不调用大模型、不写问答日志。
"""
import json
import time
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.core import search_cache
from app.core.chunker import DEFAULT_CHUNK_SIZE, DEFAULT_OVERLAP
from app.core.deps import require_roles
from app.core.embedding import EMBED_MODEL_NAME
from app.core.vector_store import status as vec_status
from app.database import get_db
from app.models.eval_log import EvalRun, EvalReview, EvalCase
from app.models.spec_doc import SpecDocument
from app.routers.agent_doc import run_search, run_search_multi
from app.routers.agent_vector import hybrid_answer
from app.schemas.common import ok

router = APIRouter(prefix="/agent", tags=["施工规范问答助手-评估"])

# backend/eval/rag_eval_set.json（app/routers/agent_eval.py → parents[2] = backend）
EVAL_SET_FILE = Path(__file__).resolve().parents[2] / "eval" / "rag_eval_set.json"

VEC_FLOOR = 0.30  # 语义向量可信阈值（与 run_search 默认一致）

MODE_DESC = {
    "hybrid": "语义 0.55 + 关键词 0.45 融合，兼顾同义改写与精确术语",
    "vector": "纯语义向量，擅长同义改写，可能漏掉精确条号术语",
    "keyword": "纯关键词（二字切分 + 人工关键词），依赖字面重合",
}

# 机器规则矩阵（文档共 11 条；1-6 为通用 RAG 质量门禁的默认实现，标注 default）
RULE_META = {
    "1": ("检索召回非空", True),
    "2": ("Top1 语义分 ≥ 0.30", True),
    "3": ("引用非空且格式合规", True),
    "4": ("答案长度合理(10~2000)", True),
    "5": ("答案覆盖预期依据实体", True),
    "6": ("置信度非兜底(low)", True),
    "7": ("引用无重复 chunk", False),
    "8": ("引用编号真实(防编造)", False),
    "9": ("未出现禁止表述", False),
    "10": ("概览类不触发深度检索", False),  # 系统无深度检索机制，按设计不适用(n/a)
    "11": ("非空库未出现兜底话术", False),
}
RULE_IDS = [str(i) for i in range(1, 12)]

# 规则 9：不应出现的表述（系统绝不该吐出的话术）
FORBIDDEN = ["作为人工智能", "我是AI模型", "我的训练数据", "根据我的知识库以外"]
# 规则 11：非空库场景的系统兜底话术（资料外题不判此条）
FALLBACK = ["抱歉，规范知识库中未检索到", "无法给出带条号的结论", "建议换一种说法", "请先在右侧"]


# --------------------------------------------------------------------------- #
# 请求模型
# --------------------------------------------------------------------------- #
class EvalRunRequest(BaseModel):
    top_k: int = Field(default=5, ge=1, le=20, description="召回数量 K")
    with_answer: bool = Field(default=True, description="是否同时跑离线混合问答，统计有依据回答比例")
    mode: str = Field(default="hybrid", description="逐题检索判定的模式：hybrid / vector / keyword")
    case_ids: list[int] | None = Field(default=None, description="指定运行的用例 id；为空则运行全部已启用用例")
    run_name: str | None = Field(default=None, description="运行名称（可选，如「调整分块后」）")


class EvalStepRequest(BaseModel):
    question_id: int = Field(description="用例 id（见 GET /agent/eval/cases）")
    top_k: int = Field(default=5, ge=1, le=20, description="召回数量 K")
    with_answer: bool = Field(default=True, description="是否同时跑离线混合问答")
    mode: str = Field(default="hybrid", description="逐题检索判定的模式：hybrid / vector / keyword")


class EvalReviewRequest(BaseModel):
    human_verdict: str | None = Field(default=None, description="approved / needs_improvement / null")
    human_note: str | None = Field(default=None, description="人工备注")


class EvalCaseBody(BaseModel):
    # 更新时可只传部分字段，因此 question 在模型层可选；必填由各接口自行校验
    question: str | None = Field(default=None, max_length=500, description="评估问题")
    type: str = Field(default="direct", description="direct / paraphrase / out_of_scope")
    expect_spec: str | None = Field(default=None, description="预期依据：规程名")
    expect_article_no: str | None = Field(default=None, description="预期依据：条号")
    expected_basis: str | None = Field(default=None, description="展示用预期依据说明")
    min_sources: int = Field(default=1, ge=1, le=20, description="最低来源要求：需命中的依据条数")
    enabled: bool = Field(default=True, description="是否启用（仅启用用例参与「运行全部」）")


# --------------------------------------------------------------------------- #
# 用例（数据）加载：以数据库为准，首次自动播种
# --------------------------------------------------------------------------- #
def _read_dataset_file() -> dict | None:
    if not EVAL_SET_FILE.exists():
        return None
    try:
        return json.loads(EVAL_SET_FILE.read_text(encoding="utf-8"))
    except ValueError:
        return None


def _dataset_meta() -> dict:
    ds = _read_dataset_file() or {}
    return {
        "name": ds.get("meta", {}).get("name", "施工安全规范知识库"),
        "version": ds.get("meta", {}).get("version", "v1"),
    }


def _ensure_seeded(db: Session):
    """把 JSON 固定问题集同步进数据库（启动时执行，可重复运行）

    同步规则：
    - 按问题文本匹配：JSON 有、库里没有 → 新增；
    - 两边都有 → 以 JSON 为准校正题型与预期依据（问题集本身的维护入口是 JSON 文件），
      但保留人工在页面上设置的「启用/停用」状态，避免重启后被重置；
    - 库里有、JSON 没有 → 视为人工新增用例，原样保留；
    - 仅在内容确有差异时提交，正常启动不会产生写操作。
    """
    ds = _read_dataset_file()
    if not ds:
        return
    try:
        existing = {c.question: c for c in db.query(EvalCase).all()}
    except Exception:  # noqa: BLE001
        return

    changed = 0
    for q in ds.get("questions", []):
        exp = q.get("expect", {})
        fields = {
            "type": q.get("type", "direct"),
            "expect_spec": exp.get("spec"),
            "expect_article_no": exp.get("article_no"),
            "expected_basis": q.get("expected_basis", ""),
        }
        case = existing.get(q["question"])
        if case is None:
            db.add(EvalCase(question=q["question"], min_sources=1, enabled=True, **fields))
            changed += 1
        elif any(getattr(case, k) != v for k, v in fields.items()):
            for k, v in fields.items():
                setattr(case, k, v)
            changed += 1

    if changed:
        db.commit()



def _load_questions(db: Session, case_ids=None, only_enabled=False) -> list[dict]:
    """从数据库读取用例，映射成评估引擎统一的 question 结构

    case_ids 与 only_enabled 二选一：指定 case_ids 跑指定用例；否则跑全部（或仅启用）用例。
    """
    qy = db.query(EvalCase)
    if case_ids:
        qy = qy.filter(EvalCase.id.in_(case_ids))
    elif only_enabled:
        qy = qy.filter(EvalCase.enabled == True)  # noqa: E712
    rows = qy.order_by(EvalCase.id).all()
    return [
        {
            "id": c.id,
            "type": c.type,
            "question": c.question,
            "expect": {
                "spec": c.expect_spec,
                "article_no": c.expect_article_no,
                "out_of_scope": c.type == "out_of_scope",
                "min_sources": c.min_sources or 1,
            },
            "expected_basis": c.expected_basis or "",
        }
        for c in rows
    ]


def _case_to_dict(c: EvalCase) -> dict:
    return {
        "id": c.id,
        "question": c.question,
        "type": c.type,
        "expect_spec": c.expect_spec,
        "expect_article_no": c.expect_article_no,
        "expected_basis": c.expected_basis,
        "min_sources": c.min_sources,
        "enabled": c.enabled,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def _is_oos(q: dict) -> bool:
    """是否「资料外」题目

    唯一口径为 expect.out_of_scope——type 字段只用于展示，
    不作为判定依据，避免两处不一致导致分母与分子统计错位。
    """
    return bool(q.get("expect", {}).get("out_of_scope"))


def _matches(cand: dict, expect: dict) -> bool:
    """候选是否命中预期依据（按规程名 + 条号匹配）"""
    if expect.get("out_of_scope"):
        return False
    an = expect.get("article_no")
    sp = expect.get("spec")
    if an and an not in (cand.get("article_no") or ""):
        return False
    if sp and sp not in (cand.get("spec") or ""):
        return False
    return True


def _build_snapshot(db: Session) -> dict:
    """1.7.3 冻结快照：当时文档列表 / 切块版本 / 模型名 / embedding 版本 / prompt 版本"""
    docs = db.query(SpecDocument).order_by(SpecDocument.id).all()
    return {
        "documents": [{"name": d.name, "chunk_count": d.chunk_count} for d in docs],
        "chunk_size": DEFAULT_CHUNK_SIZE,
        "chunk_overlap": DEFAULT_OVERLAP,
        "embed_model": EMBED_MODEL_NAME,
        "embed_version": "bge-small-zh-v1.5-v1",
        "prompt_version": "hybrid-v1",
    }


def _persist_run(db: Session, *, mode, top_k, with_answer, run_name, case_count, case_ids, dataset, summary, rows, elapsed_ms) -> int:
    """落库一条运行记录（冻结快照 + 用例范围），并保留最近 100 次（更早的删除）"""
    # 未填运行名称时自动生成可读默认名，避免历史列表整列「—」
    if not (run_name or "").strip():
        run_name = f"{mode} · K={top_k} · {case_count}条"
    run = EvalRun(
        mode=mode,
        top_k=top_k,
        with_answer=with_answer,
        run_name=run_name.strip()[:200],
        case_count=case_count,
        case_ids=case_ids,
        dataset_name=dataset.get("name"),
        dataset_version=dataset.get("version"),
        summary=summary,
        rows=rows,
        elapsed_ms=elapsed_ms,
        kb_snapshot=_build_snapshot(db),
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    try:
        old = db.query(EvalRun).order_by(desc(EvalRun.created_at)).offset(100).all()
        for o in old:
            db.delete(o)
        if old:
            db.commit()
    except Exception:  # noqa: BLE001
        pass
    return run.id


def _eval_rules(q: dict, main_cands, hy, recall_ids, with_answer) -> dict:
    """11 条机器规则（1-6 默认实现；7-11 文档要求）。返回 {规则id: True/False/None(n/a)}"""
    oos = _is_oos(q)
    ans = (hy or {}).get("answer", "") if with_answer else ""
    cites = (hy or {}).get("citations", []) if with_answer else []
    recall_ids = recall_ids or []
    r: dict[str, object] = {}

    # ---- 默认规则 1-6（通用 RAG 质量门禁）----
    if oos:
        r["1"] = None
        r["2"] = None
    else:
        r["1"] = bool(main_cands)
        top1_vec = main_cands[0].get("vector_score") if main_cands else None
        r["2"] = (top1_vec is not None and top1_vec >= VEC_FLOOR) if main_cands else False

    if not with_answer:
        r["3"] = r["4"] = r["5"] = r["6"] = None
    elif oos:
        # 资料外题本就不该有引用，置为不适用
        r["3"] = None
    else:
        r["3"] = bool(cites) and all(c.get("spec") and c.get("content") for c in cites)
        r["4"] = 10 <= len(ans) <= 2000
        exp = q.get("expect", {})
        exp_str = " ".join(filter(None, [str(exp.get("spec", "")), str(exp.get("article_no", ""))]))
        if oos or not exp_str:
            r["5"] = None
        else:
            hay = ans + " " + " ".join(
                f"{c.get('spec', '')} {c.get('article_no', '')}" for c in cites
            )
            r["5"] = (exp_str[:8] in hay) or (exp_str[:6] in hay)
        r["6"] = (hy or {}).get("confidence") in ("medium", "high") if not oos else None

    # ---- 文档规则 7-11 ----
    if cites:
        keys = [(c.get("source_type"), c.get("id")) for c in cites]
        r["7"] = len(keys) == len(set(keys))
        # 防编造：引用编号必须真实存在于本次召回集合
        r["8"] = all(c.get("id") in recall_ids for c in cites)
    else:
        r["7"] = None
        r["8"] = None

    if not with_answer:
        r["9"] = None
    else:
        r["9"] = not any(w in ans for w in FORBIDDEN)

    r["10"] = None  # 系统无深度检索机制，按设计不适用

    if not with_answer or oos:
        r["11"] = None
    else:
        r["11"] = not any(w in ans for w in FALLBACK)

    return r


def _eval_one(
    db: Session,
    q: dict,
    top_k: int,
    mode: str,
    with_answer: bool,
    corpus=None,
) -> dict:
    """单题评估：三种模式检索判定 +（可选）离线混合问答归因 + 11 条机器规则，/eval/run 与 /eval/step 共用

    corpus 传入语料快照可复用上一题已建好的快照；三种模式共用同一次候选构建，
    把历史实现里「每题 3 遍全量检索」压成 1 遍（评估耗时的大头就在这里）。
    """
    started = time.perf_counter()
    oos = _is_oos(q)
    ms = q["expect"].get("min_sources", 1)
    row: dict = {
        "id": q["id"],
        "type": q["type"],
        "out_of_scope": oos,
        "question": q["question"],
        "hit": False,
        "grounded": None,
        "oos_ok": None,
        "top1": "-",
        "top1_score": None,
        "confidence": None,
        "n_cites": 0,
        "answer": None,
        "expected": q.get("expected_basis", ""),
        "mode_hits": {m: False for m in MODE_DESC},
    }

    main_cands = None
    hy = None
    recall_ids: list = []

    if oos:
        # 资料外题不跑检索命中，诚实性由混合问答归因判定
        if with_answer:
            hy = hybrid_answer(db, q["question"], top_k=3)
            cites = hy.get("citations", [])
            no_fake = (not cites) or all((c.get("score") or 0) < 0.45 for c in cites)
            admitted = ("未检索到" in hy.get("answer", "")) or (not cites)
            row["oos_ok"] = bool(no_fake and admitted)
            row["confidence"] = hy.get("confidence")
            row["n_cites"] = len(cites)
            recall_ids = hy.get("recall_ids", [])
    else:
        multi = run_search_multi(
            db, q["question"], top_k=top_k, modes=tuple(MODE_DESC), corpus=corpus
        )
        for m in MODE_DESC:
            cands = multi[m]["candidates"]
            row["mode_hits"][m] = sum(1 for c in cands if _matches(c, q["expect"])) >= ms
            if m == mode:
                main_cands = cands
        row["hit"] = row["mode_hits"].get(mode, False)
        if main_cands:
            top1 = main_cands[0]
            row["top1"] = f"{top1.get('spec', '')}{top1.get('article_no', '')} ({top1.get('score')})"
            row["top1_score"] = top1.get("score")
        if with_answer:
            hy = hybrid_answer(db, q["question"], top_k=3)
            cites = hy.get("citations", [])
            row["grounded"] = sum(1 for c in cites if _matches(c, q["expect"])) >= ms
            row["confidence"] = hy.get("confidence")
            row["n_cites"] = len(cites)
            recall_ids = hy.get("recall_ids", [])

    if with_answer and hy:
        row["answer"] = hy.get("answer", "")
    row["rules"] = _eval_rules(q, main_cands, hy, recall_ids, with_answer)
    row["machine_pass"] = all(v for v in row["rules"].values() if v is not None)
    row["elapsed_ms"] = int((time.perf_counter() - started) * 1000)
    return row


def _do_eval(db: Session, *, top_k: int, mode: str, with_answer: bool, case_ids=None, only_enabled=False) -> dict:
    """核心跑分：返回 payload（不含 run_id），供 /eval/run 与重跑共用"""
    if case_ids:
        questions = _load_questions(db, case_ids=case_ids)
    else:
        questions = _load_questions(db, only_enabled=only_enabled)
    corpus = search_cache.get(db)  # 一次建快照，全部题目复用
    rows = [
        _eval_one(db, q, top_k=top_k, mode=mode, with_answer=with_answer, corpus=corpus)
        for q in questions
    ]

    # 参数对比：逐题已在三种模式下判定过，直接聚合
    compare = {
        m: sum(1 for r in rows if not r["out_of_scope"] and r["mode_hits"][m])
        for m in MODE_DESC
    }

    n_ans = sum(1 for r in rows if not r["out_of_scope"])
    n_oos = len(rows) - n_ans
    hit_n = sum(1 for r in rows if not r["out_of_scope"] and r["hit"])
    grounded_n = sum(1 for r in rows if not r["out_of_scope"] and r["grounded"])
    oos_n = sum(1 for r in rows if r["out_of_scope"] and r["oos_ok"])

    # 机器规则矩阵聚合
    rules_summary = {rid: {"pass": 0, "fail": 0, "na": 0} for rid in RULE_IDS}
    mp_total = mp_pass = 0
    for r in rows:
        for rid in RULE_IDS:
            v = r["rules"].get(rid)
            if v is None:
                rules_summary[rid]["na"] += 1
            elif v:
                rules_summary[rid]["pass"] += 1
                mp_pass += 1
                mp_total += 1
            else:
                rules_summary[rid]["fail"] += 1
                mp_total += 1

    try:
        vs = vec_status(db)
    except Exception:  # noqa: BLE001
        vs = {}

    return {
        "dataset": {
            **_dataset_meta(),
            "top_k": top_k,
            "mode": mode,
            "total": len(questions),
        },
        "vector_status": vs,
        "rows": rows,
        "summary": {
            "answerable": n_ans,
            "out_of_scope": n_oos,
            "hit": hit_n,
            "hit_rate": round(hit_n / n_ans, 4) if n_ans else 0,
            "grounded": grounded_n,
            "grounded_rate": round(grounded_n / n_ans, 4) if n_ans else 0,
            "oos_ok": oos_n,
            "machine_pass_rate": round(mp_pass / mp_total, 4) if mp_total else None,
            "rules_summary": rules_summary,
        },
        "compare": {"total": n_ans, "modes": compare, "desc": MODE_DESC},
        "elapsed_ms": sum(r["elapsed_ms"] for r in rows),
    }


# --------------------------------------------------------------------------- #
# 用例管理（1.7.3：运行全部 / 选中运行 / 历史重跑 的「用例」侧）
# --------------------------------------------------------------------------- #
@router.get("/eval/cases")
def eval_cases(db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    """用例列表（数据库为准，按 id 升序=原始题序；示例用例在服务启动时播种一次，删空后不会自动回填）"""
    cases = db.query(EvalCase).order_by(EvalCase.id).all()
    return ok({"cases": [_case_to_dict(c) for c in cases]})


@router.post("/eval/cases")
def eval_case_create(body: EvalCaseBody, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    if not (body.question or "").strip():
        raise HTTPException(status_code=400, detail="评估问题不能为空")
    if body.type not in ("direct", "paraphrase", "out_of_scope"):
        raise HTTPException(status_code=400, detail="type 只能是 direct / paraphrase / out_of_scope")
    c = EvalCase(**body.dict())
    c.question = body.question.strip()
    db.add(c)
    db.commit()
    db.refresh(c)
    return ok(_case_to_dict(c))


@router.put("/eval/cases/{cid}")
def eval_case_update(cid: int, body: EvalCaseBody, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    """局部更新：只传需要改的字段（如仅改 enabled 做启停）"""
    c = db.get(EvalCase, cid)
    if c is None:
        raise HTTPException(status_code=404, detail=f"用例 {cid} 不存在")
    if body.type not in ("direct", "paraphrase", "out_of_scope"):
        raise HTTPException(status_code=400, detail="type 只能是 direct / paraphrase / out_of_scope")
    payload = body.dict(exclude_unset=True)
    if "question" in payload:
        if not (payload["question"] or "").strip():
            raise HTTPException(status_code=400, detail="评估问题不能为空")
        payload["question"] = payload["question"].strip()
    for k, v in payload.items():
        setattr(c, k, v)
    db.commit()
    db.refresh(c)
    return ok(_case_to_dict(c))


@router.delete("/eval/cases/{cid}")
def eval_case_delete(cid: int, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    c = db.get(EvalCase, cid)
    if c is None:
        raise HTTPException(status_code=404, detail=f"用例 {cid} 不存在")
    db.delete(c)
    db.commit()
    return ok({"id": cid})


@router.post("/eval/cases/import")
def eval_case_import(db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    """导入示例：把 JSON 中尚未存在的用例追加进数据库（按问题文本去重）"""
    ds = _read_dataset_file()
    if not ds:
        raise HTTPException(status_code=500, detail="评估集文件不存在")
    existing = {c.question for c in db.query(EvalCase).all()}
    added = 0
    for q in ds.get("questions", []):
        if q["question"] in existing:
            continue
        exp = q.get("expect", {})
        db.add(EvalCase(
            question=q["question"],
            type=q.get("type", "direct"),
            expect_spec=exp.get("spec"),
            expect_article_no=exp.get("article_no"),
            expected_basis=q.get("expected_basis", ""),
            min_sources=1,
            enabled=True,
        ))
        added += 1
    db.commit()
    return ok({"added": added})


@router.get("/eval/set")
def eval_set(_=Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """评估问题集概览：用例构成、类型与预期依据、规则元信息（前端取 rule_meta 用）"""
    cases = db.query(EvalCase).order_by(EvalCase.id).all()
    questions = [{
        "id": c.id,
        "type": c.type,
        "question": c.question,
        "expected_basis": c.expected_basis or "",
        "out_of_scope": c.type == "out_of_scope",
        "enabled": c.enabled,
        "min_sources": c.min_sources,
        "expect_spec": c.expect_spec,
        "expect_article_no": c.expect_article_no,
    } for c in cases]
    meta = _dataset_meta()
    return ok({
        "meta": meta,
        "total": len(cases),
        "enabled": sum(1 for c in cases if c.enabled),
        "answerable": sum(1 for c in cases if c.type != "out_of_scope"),
        "out_of_scope": sum(1 for c in cases if c.type == "out_of_scope"),
        "mode_desc": MODE_DESC,
        "rule_meta": {k: {"label": v[0], "default": v[1]} for k, v in RULE_META.items()},
        "questions": questions,
    })


@router.post("/eval/run")
def eval_run(
    body: EvalRunRequest,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """运行：指定 case_ids 跑选中用例；否则跑全部已启用用例。结果落库为一次运行记录。

    body.mode 决定逐题「检索命中」按哪种模式判定（默认 hybrid），「有依据」列固定走混合问答。
    前端逐题进度请用 /eval/step，跑完后再调本接口落库。
    """
    if body.mode not in MODE_DESC:
        raise HTTPException(status_code=400, detail="mode 只能是 hybrid / vector / keyword")
    payload = _do_eval(
        db,
        top_k=body.top_k,
        mode=body.mode,
        with_answer=body.with_answer,
        case_ids=body.case_ids,
        only_enabled=body.case_ids is None,
    )
    payload["run_id"] = _persist_run(
        db,
        mode=body.mode,
        top_k=body.top_k,
        with_answer=body.with_answer,
        run_name=body.run_name,
        case_count=payload["dataset"]["total"],
        case_ids=body.case_ids,
        dataset=payload["dataset"],
        summary=payload["summary"],
        rows=payload["rows"],
        elapsed_ms=payload["elapsed_ms"],
    )
    return ok(payload)


@router.post("/eval/step")
def eval_step(
    body: EvalStepRequest,
    db: Session = Depends(get_db),
    _=Depends(require_roles("admin")),
):
    """单题评估：供前端逐题跑分、实时展示进度，判定口径与 /eval/run 完全一致

    返回 row（含三模式命中 mode_hits、11 条机器规则 rules、machine_pass、answer 文本）。
    """
    if body.mode not in MODE_DESC:
        raise HTTPException(status_code=400, detail="mode 只能是 hybrid / vector / keyword")
    questions = _load_questions(db, case_ids=[body.question_id])
    if not questions:
        raise HTTPException(status_code=404, detail=f"用例集里没有 id={body.question_id} 的用例")
    row = _eval_one(db, questions[0], top_k=body.top_k, mode=body.mode, with_answer=body.with_answer)
    try:
        vs = vec_status(db)
    except Exception:  # noqa: BLE001
        vs = {}
    return ok({"row": row, "vector_status": vs})


@router.get("/eval/runs")
def eval_runs(_=Depends(require_roles("admin")), db: Session = Depends(get_db)):
    """1.7.3 运行历史：最近 100 次（倒序），用于历史对比与重跑"""
    qs = db.query(EvalRun).order_by(desc(EvalRun.created_at)).limit(100).all()
    items = []
    for r in qs:
        s = r.summary or {}
        items.append({
            "id": r.id,
            "created_at": r.created_at.isoformat() if r.created_at else None,
            "mode": r.mode,
            "top_k": r.top_k,
            "with_answer": r.with_answer,
            "run_name": r.run_name,
            "case_count": r.case_count,
            "hit_rate": s.get("hit_rate"),
            "grounded_rate": s.get("grounded_rate"),
            "oos_ok": s.get("oos_ok"),
            "out_of_scope": s.get("out_of_scope"),
            "machine_pass_rate": s.get("machine_pass_rate"),
            "elapsed_ms": r.elapsed_ms,
            "human_verdict": r.review.human_verdict if r.review else None,
        })
    return ok({"runs": items})


@router.get("/eval/runs/{run_id}")
def eval_run_detail(run_id: int, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    """1.7.5 对比视图：返回单次运行的完整结果（含逐题 rows 与快照），用于两次运行并排 diff"""
    run = db.get(EvalRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"运行记录 {run_id} 不存在")
    return ok({
        "id": run.id,
        "created_at": run.created_at.isoformat() if run.created_at else None,
        "mode": run.mode,
        "top_k": run.top_k,
        "with_answer": run.with_answer,
        "run_name": run.run_name,
        "case_count": run.case_count,
        "dataset": {"name": run.dataset_name, "version": run.dataset_version},
        "summary": run.summary,
        "rows": run.rows,
        "elapsed_ms": run.elapsed_ms,
        "kb_snapshot": run.kb_snapshot,
        "human_verdict": run.review.human_verdict if run.review else None,
    })


@router.post("/eval/runs/{run_id}/rerun")
def eval_rerun(run_id: int, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    """1.7.3 对历史运行「重跑」：用当时冻结的配置（mode/top_k/with_answer/case_ids）再跑一次并落库新记录"""
    run = db.get(EvalRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"运行记录 {run_id} 不存在")
    payload = _do_eval(
        db,
        top_k=run.top_k,
        mode=run.mode,
        with_answer=run.with_answer,
        case_ids=run.case_ids,
        only_enabled=run.case_ids is None,
    )
    payload["run_id"] = _persist_run(
        db,
        mode=run.mode,
        top_k=run.top_k,
        with_answer=run.with_answer,
        # 重跑自动带「·重跑」后缀，便于在历史里区分来源；避免叠加「重跑·重跑」
        run_name=f"{(run.run_name or '').replace('·重跑', '')} · 重跑#{run.id}",
        case_count=payload["dataset"]["total"],
        case_ids=run.case_ids,
        dataset=payload["dataset"],
        summary=payload["summary"],
        rows=payload["rows"],
        elapsed_ms=payload["elapsed_ms"],
    )
    return ok(payload)


@router.post("/eval/runs/{run_id}/review")
def eval_review(run_id: int, body: EvalReviewRequest, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    """1.7.4 双轨评价的人工一轨：标记「认可 / 需改进」与备注"""
    if body.human_verdict not in (None, "approved", "needs_improvement"):
        raise HTTPException(status_code=400, detail="human_verdict 只能是 approved / needs_improvement / null")
    run = db.get(EvalRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"运行记录 {run_id} 不存在")
    rev = run.review or EvalReview(run_id=run_id)
    rev.human_verdict = body.human_verdict
    rev.human_note = body.human_note
    rev.reviewed_by = "admin"
    rev.reviewed_at = datetime.now()
    db.add(rev)
    db.commit()
    db.refresh(rev)
    return ok({"run_id": run_id, "human_verdict": rev.human_verdict})
