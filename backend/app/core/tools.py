"""Agent 工具层：定义可被大模型调用的真实工具（function calling）

对应项目三验收项：
- A-01 至少两个真实工具（知识检索 + 业务数据查询）
- A-02 模型自主选择工具与参数（schema 由本模块声明，传给 Qwen 的 tools 参数）
- A-04 权限校验：业务查询强制按角色/所属矿山过滤（effective_mine）
- A-06 失败处理：工具异常时返回错误文本给模型自我纠正，不抛 500

设计约束：
- 所有数据库访问走 ORM 参数化查询，禁止字符串拼接 SQL（防注入）；
- 工具返回纯文本（截断保护），由 Agent 循环回灌为 role=tool 消息。
"""
import json

from sqlalchemy import func as sa_func
from sqlalchemy.orm import Session

from app.core.deps import effective_mine
from app.core.vector_store import search_all, to_citation
from app.core.observ import observe
from app.models.alert import Alert
from app.models.personnel import PersonnelTrack
from app.models.production import ProductionPlan
from app.models.safety import SafetyMetric
from app.models.user import User

# 单个工具结果回灌给模型的最大字符数（防止上下文爆炸）
MAX_TOOL_RESULT_CHARS = 1500

# ---------------------------------------------------------------------------
# 工具 Schema（OpenAI function calling 格式，直接传给 Qwen 的 tools 参数）
# ---------------------------------------------------------------------------
TOOL_SCHEMAS = [
    {
        "type": "function",
        "function": {
            "name": "knowledge_search",
            "description": (
                "检索本地施工/煤矿安全规范知识库（内置规程条文 + 已上传资料）。"
                "凡涉及规范、条号、处置措施、操作规程的问题，都应先调用本工具获取依据，"
                "再基于检索到的条文作答，禁止凭空编造条号。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "question": {
                        "type": "string",
                        "description": "用于语义检索的问题或关键词，如'瓦斯浓度超过多少必须撤人'",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "返回条文数量，1~5，默认 3",
                    },
                },
                "required": ["question"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "business_query",
            "description": (
                "查询平台业务数据库的实时数据：未处理报警(alerts)、最新安全监测指标(metrics)、"
                "产量计划(production)、井下人员分布(personnel)。"
                "涉及'当前/最新/今天'等实时业务数据的问题必须调用本工具，不得凭记忆回答。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity": {
                        "type": "string",
                        "enum": ["alerts", "metrics", "production", "personnel"],
                        "description": "要查询的业务对象",
                    },
                    "mine_id": {
                        "type": "integer",
                        "description": "矿山 id，可选；不传则按当前用户权限范围查询",
                    },
                    "zone": {
                        "type": "string",
                        "description": "区域编码过滤（可选），如 '采煤工作面'",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "返回条数上限，1~20，默认 5",
                    },
                },
                "required": ["entity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "weather_query",
            "description": (
                "查询指定城市的实时天气（温度/天气现象/风力/湿度，数据来自 Open-Meteo 公共气象服务）。"
                "用户问天气、下雪下雨、户外作业条件时调用本工具。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "城市名（中文或拼音），如'太原'、'北京'",
                    },
                },
                "required": ["city"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "safety_summary",
            "description": (
                "汇总当前安全态势快照：未处理报警分级统计（提示/一般/严重）、"
                "距上次严重报警天数、关键监测指标（瓦斯/一氧化碳/粉尘/水位最新值）、"
                "产量计划完成率。当用户问「当前安全态势/要不要撤人/能否作业/整体是否安全」时调用，"
                "用于先拿到一份综合结论；具体处置措施仍需配合 knowledge_search 检索规程条号。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "mine_id": {
                        "type": "integer",
                        "description": "矿山 id，可选；不传则按当前用户权限范围统计",
                    },
                },
                "required": [],
            },
        },
    },
]


# ---------------------------------------------------------------------------
# 工具实现（executor）
# ---------------------------------------------------------------------------
@observe(name="knowledge_search", run_type="retriever", args_to_ignore=["db"])
def _knowledge_search(db: Session, question: str, top_k: int = 3) -> tuple[str, list[dict]]:
    """检索知识库，返回 (给模型看的文本, 引用列表)"""
    top_k = max(1, min(int(top_k or 3), 5))
    items = search_all(db, question, top_k=top_k)
    if not items:
        return "未检索到相关条文。请告知用户知识库中没有找到依据，并给出通用安全建议。", []

    lines, citations = [], []
    for i, item in enumerate(items, 1):
        cit = to_citation(item)
        loc = f"《{cit['spec']}》{cit.get('article_no') or ''}".strip()
        lines.append(f"[{i}] {loc}\n{cit['content']}")
        citations.append(cit)
    return "\n\n".join(lines), citations


@observe(name="business_query", run_type="tool", args_to_ignore=["db", "user"])
def _business_query(db: Session, user, entity: str, mine_id: int | None = None,
                    zone: str | None = None, limit: int = 5) -> str:
    """查询业务数据：按角色/矿山隔离（A-04），全部走 ORM 参数化查询"""
    limit = max(1, min(int(limit or 5), 20))
    eff_mine = effective_mine(user, mine_id)

    if entity == "alerts":
        q = db.query(Alert).filter(Alert.status == 0)  # 未处理报警
        if eff_mine is not None:
            q = q.filter(Alert.mine_id == eff_mine)
        if zone:
            q = q.filter(Alert.zone_code == zone)
        rows = q.order_by(Alert.level.desc(), Alert.alert_time.desc()).limit(limit).all()
        total = q.count()
        if not rows:
            return f"当前没有未处理报警（权限范围内共查询到 {total} 条）。"
        lines = [f"未处理报警共 {total} 条，前 {len(rows)} 条："]
        for a in rows:
            lines.append(
                f"- [{a.alert_time or a.created_at}] {a.alert_type} 级别{a.level} "
                f"区域:{a.zone_code or '-'} 内容:{a.content or '-'}"
            )
        return "\n".join(lines)

    if entity == "metrics":
        # 每个区域 + 指标类型取最新一条：先聚合出最新时间，再回查具体值
        sub = db.query(
            SafetyMetric.zone_code,
            SafetyMetric.metric_type,
            sa_func.max(SafetyMetric.collect_time).label("t"),
        )
        if eff_mine is not None:
            sub = sub.filter(SafetyMetric.mine_id == eff_mine)
        if zone:
            sub = sub.filter(SafetyMetric.zone_code == zone)
        latest_rows = sub.group_by(SafetyMetric.zone_code, SafetyMetric.metric_type).limit(limit * 4).all()
        if not latest_rows:
            return "未查询到安全监测数据。"
        out = []
        for z, t, _ in latest_rows:
            q2 = db.query(SafetyMetric).filter(
                SafetyMetric.zone_code == z, SafetyMetric.metric_type == t
            )
            if eff_mine is not None:
                q2 = q2.filter(SafetyMetric.mine_id == eff_mine)
            m = q2.order_by(SafetyMetric.collect_time.desc()).first()
            if m:
                out.append(f"- {z} {m.metric_type}={m.metric_value}{m.unit or ''}（{m.collect_time}）")
        if not out:
            return "未查询到安全监测数据。"
        return "最新安全监测指标：\n" + "\n".join(out)

    if entity == "production":
        q = db.query(ProductionPlan)
        if eff_mine is not None:
            q = q.filter(ProductionPlan.mine_id == eff_mine)
        rows = q.order_by(ProductionPlan.plan_date.desc()).limit(limit).all()
        if not rows:
            return "未查询到产量计划数据。"
        lines = ["最近的产量计划："]
        for p in rows:
            status_text = {0: "待执行", 1: "执行中", 2: "已完成"}.get(p.status, str(p.status))
            rate = (float(p.actual_output) / float(p.plan_output) * 100) if float(p.plan_output or 0) else 0
            lines.append(
                f"- {p.plan_date} {p.shift or '-'}班 计划{p.plan_output}吨 实际{p.actual_output or 0}吨 "
                f"({status_text}，完成率{rate:.0f}%)"
            )
        return "\n".join(lines)

    if entity == "personnel":
        # 人员轨迹表无 mine_id，经 worker_id → t_user.mine_id 实现矿山级隔离（A-04）
        q = db.query(PersonnelTrack).join(User, PersonnelTrack.worker_id == User.id)
        if eff_mine is not None:
            q = q.filter(User.mine_id == eff_mine)
        rows = q.order_by(PersonnelTrack.track_time.desc()).limit(200).all()
        # 每个 worker 取最新一条
        seen, out = set(), []
        for t in rows:
            if t.worker_id in seen:
                continue
            seen.add(t.worker_id)
            out.append(f"- 人员#{t.worker_id} 区域:{t.zone_code} 深度Z:{t.pos_z or '-'}（{t.track_time}）")
            if len(out) >= limit:
                break
        if not out:
            return "未查询到井下人员定位数据。"
        return f"井下人员最新定位（共 {len(seen)} 人有轨迹记录）：\n" + "\n".join(out)

    return f"未知的业务对象：{entity}。可选值：alerts / metrics / production / personnel。"


# WMO 天气代码 → 中文描述（Open-Meteo current weather_code）
_WMO_CODES = {
    0: "晴", 1: "大致晴朗", 2: "多云", 3: "阴",
    45: "雾", 48: "雾凇", 51: "毛毛雨(轻)", 53: "毛毛雨", 55: "毛毛雨(重)",
    56: "冻毛毛雨(轻)", 57: "冻毛毛雨(重)", 61: "小雨", 63: "中雨", 65: "大雨",
    66: "冻雨(轻)", 67: "冻雨(重)", 71: "小雪", 73: "中雪", 75: "大雪", 77: "雪粒",
    80: "阵雨(轻)", 81: "阵雨", 82: "阵雨(强)", 85: "阵雪(轻)", 86: "阵雪(强)",
    95: "雷阵雨", 96: "雷阵雨伴冰雹", 99: "强雷阵雨伴冰雹",
}


@observe(name="weather_query", run_type="tool")
def _weather_query(city: str) -> str:
    """查询城市实时天气：Open-Meteo 免费公共接口（无需 API Key），走标准库 urllib"""
    import urllib.parse
    import urllib.request

    city = (city or "").strip()
    if not city:
        return "未提供城市名，无法查询天气。"
    try:
        geo_url = (
            "https://geocoding-api.open-meteo.com/v1/search?name="
            + urllib.parse.quote(city)
            + "&count=1&language=zh&format=json"
        )
        with urllib.request.urlopen(geo_url, timeout=10) as resp:
            geo = json.loads(resp.read().decode("utf-8"))
        results = geo.get("results") or []
        if not results:
            return f"未找到城市「{city}」的地理信息，请确认城市名后重试。"
        loc = results[0]

        wx_url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={loc['latitude']}"
            f"&longitude={loc['longitude']}&current=temperature_2m,relative_humidity_2m,"
            "weather_code,wind_speed_10m&timezone=auto"
        )
        with urllib.request.urlopen(wx_url, timeout=10) as resp:
            wx = json.loads(resp.read().decode("utf-8"))
        cur = wx.get("current") or {}
        if not cur:
            return f"「{loc.get('name', city)}」天气数据暂不可用。"
        code = cur.get("weather_code")
        code = int(code) if code is not None else -1
        desc = _WMO_CODES.get(code, f"天气代码{code}")
        return (
            f"{loc.get('name', city)}（{loc.get('country', '')}{loc.get('admin1', '')}）实时天气：\n"
            f"- 天气现象：{desc}\n"
            f"- 气温：{cur.get('temperature_2m')}°C\n"
            f"- 相对湿度：{cur.get('relative_humidity_2m')}%\n"
            f"- 风速：{cur.get('wind_speed_10m')} km/h\n"
            f"- 数据来源：Open-Meteo（{cur.get('time', '')} 当地时间）"
        )
    except Exception as e:  # noqa: BLE001
        return f"天气查询失败：{e}。请如实告知用户暂时无法获取天气数据。"


# ---------------------------------------------------------------------------
# 业务域工具：安全态势综述（summarize），与 business_query(列原始记录) 互补
# ---------------------------------------------------------------------------
@observe(name="safety_summary", run_type="tool", args_to_ignore=["db", "user"])
def _safety_summary(db: Session, user, mine_id: int | None = None) -> str:
    """汇总当前安全态势：未处理报警分级统计 + 距上次严重报警天数 + 关键监测指标
    + 产量完成率，供 Agent 回答「当前安全态势/能否作业/是否撤人」类问题时调用。
    它是「综合快照」，business_query 则是「按实体列出原始记录」，两者用途不同。"""
    from collections import Counter
    from datetime import date

    eff = effective_mine(user, mine_id)

    # 未处理报警分级统计
    q = db.query(Alert).filter(Alert.status == 0)
    if eff is not None:
        q = q.filter(Alert.mine_id == eff)
    alerts = q.all()
    lv = Counter(a.level for a in alerts)
    pending = {1: lv.get(1, 0), 2: lv.get(2, 0), 3: lv.get(3, 0)}

    # 距上次严重报警天数（安全天数）
    last_sev = db.query(Alert).filter(Alert.level == 3)
    if eff is not None:
        last_sev = last_sev.filter(Alert.mine_id == eff)
    last_sev = last_sev.order_by(Alert.alert_time.desc()).first()
    if last_sev and last_sev.alert_time:
        safety_days = (date.today() - last_sev.alert_time.date()).days
    else:
        safety_days = 0

    # 关键监测指标最新值（瓦斯/一氧化碳/粉尘/水位）
    metric_lines = []
    for mt in ("瓦斯浓度", "一氧化碳", "粉尘浓度", "水位"):
        sub = db.query(
            SafetyMetric.zone_code, sa_func.max(SafetyMetric.collect_time).label("t")
        ).filter(SafetyMetric.metric_type == mt)
        if eff is not None:
            sub = sub.filter(SafetyMetric.mine_id == eff)
        latest = sub.group_by(SafetyMetric.zone_code).order_by(
            sa_func.max(SafetyMetric.collect_time).desc()
        ).limit(1).all()
        if not latest:
            continue
        z = latest[0][0]
        m = db.query(SafetyMetric).filter(
            SafetyMetric.zone_code == z, SafetyMetric.metric_type == mt
        )
        if eff is not None:
            m = m.filter(SafetyMetric.mine_id == eff)
        m = m.order_by(SafetyMetric.collect_time.desc()).first()
        if m:
            metric_lines.append(
                f"- {z} {m.metric_type}={m.metric_value}{m.unit or ''}（{m.collect_time}）"
            )

    # 产量计划完成率
    pq = db.query(ProductionPlan)
    if eff is not None:
        pq = pq.filter(ProductionPlan.mine_id == eff)
    plans = pq.order_by(ProductionPlan.plan_date.desc()).limit(5).all()
    if plans:
        total_plan = sum(float(p.plan_output or 0) for p in plans)
        total_actual = sum(float(p.actual_output or 0) for p in plans)
        rate = (total_actual / total_plan * 100) if total_plan else 0
        prod_line = (
            f"最近 {len(plans)} 个班次计划 {total_plan:.0f} 吨、实际 {total_actual:.0f} 吨，"
            f"综合完成率 {rate:.0f}%"
        )
    else:
        prod_line = "暂无产量计划数据"

    return (
        "当前安全态势快照（按当前用户权限范围）：\n"
        f"- 未处理报警 {len(alerts)} 条（严重 {pending[3]} / 一般 {pending[2]} / 提示 {pending[1]}）\n"
        f"- 距上次严重报警已 {safety_days} 天\n"
        "- 关键监测指标：\n"
        + ("\n".join(metric_lines) if metric_lines else "  无监测数据")
        + "\n"
        f"- 产量：{prod_line}\n"
        "（涉及具体处置措施/规程条号，请配合 knowledge_search 检索规范条文。）"
    )


# ---------------------------------------------------------------------------
# 统一执行入口：Agent 循环里按模型给出的 name/arguments 调用（A-06 失败兜底）
# ---------------------------------------------------------------------------
def call_tool(name: str, arguments: str | dict, user, db: Session) -> tuple[str, list[dict]]:
    """执行一个工具调用，返回 (给模型的文本结果, 引用列表)。

    任何异常都转为错误文本回灌给模型，由其决定换工具或如实告知用户，绝不抛 500。
    """
    citations: list[dict] = []
    try:
        if isinstance(arguments, str):
            args = json.loads(arguments) if arguments.strip() else {}
        else:
            args = dict(arguments or {})
        if not isinstance(args, dict):
            return "工具参数格式错误：arguments 必须是 JSON 对象。", citations

        if name == "knowledge_search":
            content, citations = _knowledge_search(db, **{
                "question": str(args.get("question") or ""),
                "top_k": args.get("top_k", 3),
            })
        elif name == "business_query":
            content = _business_query(
                db, user,
                entity=str(args.get("entity") or ""),
                mine_id=args.get("mine_id"),
                zone=args.get("zone"),
                limit=args.get("limit", 5),
            )
        elif name == "weather_query":
            content = _weather_query(str(args.get("city") or ""))
        elif name == "safety_summary":
            content = _safety_summary(db, user, mine_id=args.get("mine_id"))
        else:
            return f"不存在的工具：{name}。可用工具：knowledge_search / business_query / weather_query / safety_summary。", citations
    except TypeError as e:
        return f"工具参数不合法：{e}", citations
    except Exception as e:  # noqa: BLE001
        return f"工具执行失败：{e}。请检查参数后重试，或如实告知用户无法获取该数据。", citations

    if len(content) > MAX_TOOL_RESULT_CHARS:
        content = content[:MAX_TOOL_RESULT_CHARS] + f"\n…（结果过长已截断，原长 {len(content)} 字符）"
    return content, citations
