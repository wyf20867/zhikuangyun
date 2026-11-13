"""命令行现场演示：用真实模型 + 真实工具跑一次多智能体协同研判。

用途：网页演示之外的第二条可验证路径，评审可直接看终端里的派发计划、
并行执行、共享事实板依赖和父子运行记录。不写任何业务数据，只在
t_multi_agent_run / t_multi_agent_step 留下本次运行记录。

用法（在 backend 目录下）：
    ../.venv/Scripts/python.exe scripts/demo_multi_agent.py
    ../.venv/Scripts/python.exe scripts/demo_multi_agent.py "今天露天作业能开工吗？"

说明：脚本用 FastAPI 的依赖覆盖注入一个 admin 身份，因此不需要登录口令；
模型服务仍走真实的「模型服务管理」默认配置或 .env 里的 DASHSCOPE_API_KEY。
"""
import os
import sys
from pathlib import Path

# 从 backend/scripts/ 直接运行时，脚本目录会优先于项目根目录进入 sys.path，
# 可能误命中 site-packages 里同名的 app 包；这里显式把 backend/ 放到最前。
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("SAFETY_REFRESH_ENABLED", "false")

import json  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app.core.deps import get_current_user  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.multi_agent_run import MultiAgentRun, MultiAgentStep  # noqa: E402

DEFAULT_QUESTION = "当前有未处理的瓦斯报警，按规程该怎么处置？暴雨预警下要不要撤人？"

ROLE_NAMES = {
    "coordinator": "协调 Agent", "data_agent": "安全生产数据员",
    "policy_agent": "规程检索员", "weather_agent": "外部气象员",
    "reviewer": "审核汇总 Agent",
}

# 只用于覆盖鉴权依赖；工具层仍按 admin 角色走原有权限校验与矿山隔离
DEMO_USER = SimpleNamespace(
    id=1, username="admin", real_name="演示管理员", role="admin",
    mine_id=None, status=1,
)
app.dependency_overrides[get_current_user] = lambda: DEMO_USER


def main() -> int:
    question = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_QUESTION
    print("=" * 72)
    print("智矿云 · 多智能体协同研判（真实模型 + 真实工具）")
    print("=" * 72)
    print(f"问题：{question}\n")

    with TestClient(app) as client:
        res = client.post("/api/v1/agent/multi/ask", json={"question": question})
        if res.status_code != 200:
            print(f"接口返回 {res.status_code}: {res.text[:400]}")
            return 1
        events = []
        for line in res.text.splitlines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload and payload != "[DONE]":
                events.append(json.loads(payload))

        answer_parts = []
        run_id = None
        for e in events:
            t = e.get("type")
            if t == "stage":
                print(f"[阶段] {e.get('label')}")
            elif t == "plan":
                src = "模型决策" if e.get("source") == "model" else "内置规则降级"
                print(f"[派发] 场景={e.get('scenario')}；来源={src}")
                for a in e.get("assignments", []):
                    dep = f"；依赖 {','.join(a['depends_on'])}" if a.get("depends_on") else ""
                    print(f"        → {a['name']}：{a['task']}{dep}")
                print()
            elif t == "agent_start":
                print(f"  ▸ {e['name']} 开始执行")
            elif t == "agent_tool":
                flag = "成功" if e.get("ok") else "失败"
                print(f"      · {e['name']} {flag}：{e.get('brief', '')[:90]}")
            elif t == "agent_done":
                print(f"  ✓ {e['name']} 完成（{e.get('elapsed_ms')} ms，{e.get('tool_calls')} 次工具）")
                print(f"      结论：{e.get('summary', '')[:140]}")
            elif t == "notice":
                print(f"  ! 提示：{e.get('message')}")
            elif t == "error":
                print(f"  ✗ 错误：{e.get('message')}")
            elif t == "answer":
                answer_parts.append(e.get("content", ""))
            elif t == "done":
                run_id = e.get("run_id")
                print()
                print("-" * 72)
                print("".join(answer_parts))
                print("-" * 72)
                print(f"运行记录 #{run_id}｜状态={e.get('status')}｜终止原因={e.get('termination_reason')}"
                      f"｜角色数={e.get('agent_count')}｜工具调用={e.get('tool_calls')}"
                      f"｜耗时={e.get('elapsed_ms')} ms")

        if not run_id:
            print("未收到 done 事件，请检查模型服务配置")
            return 1

    db = SessionLocal()
    try:
        run = db.query(MultiAgentRun).filter(MultiAgentRun.id == run_id).first()
        steps = db.query(MultiAgentStep).filter(MultiAgentStep.run_id == run_id).order_by(MultiAgentStep.seq).all()
        print(f"\n落库核对：t_multi_agent_run 1 条（status={run.status if run else '缺失'}），"
              f"t_multi_agent_step {len(steps)} 条")
        for s in steps:
            print(f"  #{s.id} seq={s.seq} {s.agent_name:<16} phase={s.phase:<6} "
                  f"status={s.status:<7} 父步骤={s.parent_step_id or '—'} "
                  f"依赖={s.depends_on or '—'}")
        return 0 if run and len(steps) >= 4 else 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
