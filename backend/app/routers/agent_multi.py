"""多智能体协同研判接口（扩展能力）

- POST /api/v1/agent/multi/ask  SSE 流式推送：协调派发 → 并行子 Agent → 共享事实板 → 审核汇总
- GET  /api/v1/agent/multi/runs 运行记录列表（按用户隔离）
- GET  /api/v1/agent/multi/runs/{id} 父子运行链详情

与项目三的 /agent/ask-agent 完全独立：原单 Agent 链路一行未改，
工具层、权限层、失败处理、脱敏逻辑全部复用，不引入新的数据写入能力。
"""
import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.database import get_db
from app.models.multi_agent_run import MultiAgentRun, MultiAgentStep
from app.routers.agent_online import SSE_HEADERS, _load_agent_settings, _resolve_provider, _sse
from app.services.multi_agent import MULTI_AGENT_TIMEOUT, Collaboration

router = APIRouter(prefix="/agent/multi", tags=["多智能体协同研判"])


class MultiAgentRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="研判问题")


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False)


def _persist(user_id: int | None, question: str, collab: Collaboration,
             status: str, reason: str, error: str) -> int | None:
    """成功、部分成功、超时、异常、客户端中止一律留痕（不虚报状态）。"""
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        run = MultiAgentRun(
            user_id=user_id,
            question=question[:500],
            scenario=(collab.plan.get("scenario") or "")[:200] or None,
            plan=_json(collab.plan),
            plan_source=collab.plan_source,
            blackboard=_json({
                r: {k: v for k, v in e.items() if k != "citations"}
                for r, e in collab.blackboard.items()
            }),
            final_answer=collab.final_answer or None,
            status=status,
            termination_reason=reason,
            error_message=error[:1000] if error else None,
            agent_count=len(collab.steps),
            tool_calls=collab.tool_calls,
            elapsed_ms=collab.elapsed_ms(),
        )
        db.add(run)
        db.flush()
        parent_step_id = None
        for s in collab.steps:
            step = MultiAgentStep(
                run_id=run.id,
                parent_step_id=None if s["role"] == "coordinator" else parent_step_id,
                seq=s["seq"],
                agent_role=s["role"],
                agent_name=s["name"],
                phase=s["phase"],
                task=s["task"],
                depends_on=s["depends_on"],
                status=s["status"],
                tool_trace=s["tool_trace"],
                result_brief=s["result_brief"],
                citations=s["citations"],
                error=s["error"] or None,
                elapsed_ms=s["elapsed_ms"],
            )
            db.add(step)
            db.flush()
            if s["role"] == "coordinator":
                parent_step_id = step.id
        db.commit()
        return run.id
    except Exception:  # noqa: BLE001 - 落库失败不影响本次回答
        db.rollback()
        return None
    finally:
        db.close()


@router.post("/ask")
async def multi_agent_ask(
    body: MultiAgentRequest,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """多智能体协同研判：协调 Agent 派发 → 专业 Agent 并行 → 审核 Agent 汇总。"""

    async def error_stream(message: str):
        yield _sse({"type": "error", "message": message})
        yield "data: [DONE]\n\n"

    provider = _resolve_provider(db)
    if not provider["api_key"]:
        return StreamingResponse(
            error_stream("未配置模型服务商：请在「模型服务管理」添加默认服务商，"
                         "或设置环境变量 DASHSCOPE_API_KEY；多智能体演示不会伪造模型结果"),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )
    settings = _load_agent_settings(db)
    queue: asyncio.Queue = asyncio.Queue()

    def emit(event: dict):
        # put_nowait 是同步的：任务被取消时 finally 里仍能把事件与结束信号送出去
        queue.put_nowait(event)

    collab = Collaboration(body.question, provider, settings, user, emit)

    async def orchestrate():
        status, reason, error = "failed", "exception", ""
        try:
            result = await asyncio.wait_for(collab.run(), timeout=MULTI_AGENT_TIMEOUT)
            status, reason = result["status"], result["termination_reason"]
            # 最终答复已由审核汇总 Agent 的流式回调逐 token 推送，这里不再整段切块重复输出
            emit({
                "type": "citations", "citations": result["citations"],
            })
        except asyncio.TimeoutError:
            status, reason = "timeout", "timeout"
            error = (
                f"多智能体协同执行超时（总上限 {MULTI_AGENT_TIMEOUT}s）：审核汇总 Agent 未完成，"
                "本次没有最终结论；页面上已经出现的文字只是中断前的草稿"
            )
            emit({"type": "notice", "message": error})
            emit({"type": "error", "message": error})
        except asyncio.CancelledError:
            status, reason = "failed", "client_abort"
            error = "客户端中止了本次协同研判"
            raise
        except Exception as exc:  # noqa: BLE001
            status, reason = "failed", "exception"
            error = f"多智能体协同失败：{exc}"
            emit({"type": "notice", "message": error})
            emit({"type": "error", "message": error})
        finally:
            run_id = _persist(getattr(user, "id", None), body.question, collab, status, reason, error)
            try:
                emit({
                    "type": "done",
                    "run_id": run_id,
                    "status": status,
                    "termination_reason": reason,
                    "elapsed_ms": collab.elapsed_ms(),
                    "agent_count": len(collab.steps),
                    "tool_calls": collab.tool_calls,
                    "plan_source": collab.plan_source,
                    # 超时/异常/中止时，已推给前端的 answer 只是半成品，必须明确标注
                    "draft": reason in ("timeout", "exception", "client_abort"),
                })
            finally:
                queue.put_nowait(None)

    async def event_stream():
        task = asyncio.create_task(orchestrate())
        try:
            while True:
                event = await queue.get()
                if event is None:
                    break
                yield _sse(event)
            yield "data: [DONE]\n\n"
        finally:
            if not task.done():
                task.cancel()

    return StreamingResponse(event_stream(), media_type="text/event-stream", headers=SSE_HEADERS)


def _run_dict(r: MultiAgentRun, with_detail: bool = False, db: Session | None = None) -> dict:
    def load(value, fallback):
        try:
            return json.loads(value or "null") or fallback
        except (json.JSONDecodeError, TypeError):
            return fallback

    item = {
        "id": r.id,
        "question": r.question,
        "scenario": r.scenario,
        "plan": load(r.plan, {}),
        "plan_source": r.plan_source,
        "blackboard": load(r.blackboard, {}),
        "final_answer": r.final_answer,
        "status": r.status,
        "termination_reason": r.termination_reason,
        "error_message": r.error_message,
        "agent_count": r.agent_count,
        "tool_calls": r.tool_calls,
        "elapsed_ms": r.elapsed_ms,
        "created_at": r.created_at.strftime("%Y-%m-%d %H:%M:%S") if r.created_at else None,
    }
    if with_detail and db is not None:
        rows = (
            db.query(MultiAgentStep)
            .filter(MultiAgentStep.run_id == r.id)
            .order_by(MultiAgentStep.seq, MultiAgentStep.id)
            .all()
        )
        item["steps"] = [{
            "id": s.id,
            "parent_step_id": s.parent_step_id,
            "seq": s.seq,
            "role": s.agent_role,
            "name": s.agent_name,
            "phase": s.phase,
            "task": s.task,
            "depends_on": [x for x in (s.depends_on or "").split(",") if x],
            "status": s.status,
            "tool_trace": load(s.tool_trace, []),
            "result_brief": s.result_brief,
            "citations": load(s.citations, []),
            "error": s.error,
            "elapsed_ms": s.elapsed_ms,
        } for s in rows]
    return item


@router.get("/runs")
def list_multi_agent_runs(
    limit: int = 20,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """运行记录：普通用户仅本人，admin 可见全部。"""
    limit = max(1, min(limit, 100))
    q = db.query(MultiAgentRun)
    if getattr(user, "role", None) != "admin":
        q = q.filter(MultiAgentRun.user_id == user.id)
    total = q.count()
    rows = q.order_by(MultiAgentRun.id.desc()).limit(limit).all()
    return {
        "code": 0, "message": "ok",
        "data": {"total": total, "list": [_run_dict(r) for r in rows]},
    }


@router.get("/runs/{run_id}")
def get_multi_agent_run(
    run_id: int,
    db: Session = Depends(get_db),
    user=Depends(get_current_user),
):
    """父子运行链详情：可展开每个智能体的任务、工具、结论与依赖关系。"""
    r = db.query(MultiAgentRun).filter(MultiAgentRun.id == run_id).first()
    if not r:
        raise HTTPException(status_code=404, detail="运行记录不存在")
    if getattr(user, "role", None) != "admin" and r.user_id != user.id:
        raise HTTPException(status_code=403, detail="无权查看他人的运行记录")
    return {"code": 0, "message": "ok", "data": _run_dict(r, with_detail=True, db=db)}
