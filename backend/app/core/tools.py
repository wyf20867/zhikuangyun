"""Agent 工具层：定义可被大模型调用的真实工具（function calling）

对应项目三验收项：
- A-01 六个真实工具：知识检索、业务查询、态势聚合 + 三个外部信息查询
- A-02 模型自主选择工具与参数（TOOL_SCHEMAS 传给 Qwen 的 tools 参数）
- A-04 参数用 Pydantic 强校验；工具级角色策略与项目一 REST 路由保持一致，
       业务数据再经 effective_mine 做矿山级隔离
- A-06 真失败抛 ToolError，由 call_tool 转成 ToolResult(ok=False)，
       错误文本回灌模型，绝不把失败标成成功，也不抛 500
- A-07 落库与 SSE 事件中的参数统一经 redact_args 脱敏

设计约束：
- 所有数据库访问走 ORM 参数化查询，禁止字符串拼接 SQL（防注入）；
- 工具返回纯文本（截断保护），由 Agent 循环回灌为 role=tool 消息；
- 外部服务未配置密钥或调用失败时一律如实报错，禁止伪造数据。
"""
import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func as sa_func
from sqlalchemy.orm import Session

from app.core import apispace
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

_SENSITIVE_KEY_RE = re.compile(
    r"(key|token|secret|password|authorization|credential|cookie)", re.I
)


class ToolError(Exception):
    """工具真实失败：网络异常、密钥缺失、外部服务报错、接口结构异常、参数非法。"""


class ToolPermissionError(ToolError):
    """当前用户无权访问该工具或该业务实体（A-04）。"""


@dataclass
class ToolResult:
    """结构化工具结果：ok 由执行状态决定，不再靠返回文本前缀猜测。"""

    ok: bool
    content: str
    citations: list[dict] = field(default_factory=list)
    error: str = ""


def redact_args(args: dict) -> dict:
    """A-07：运行记录与 SSE 事件中的参数脱敏，避免密钥/令牌被记录或展示。"""
    out: dict[str, Any] = {}
    for key, value in (args or {}).items():
        if _SENSITIVE_KEY_RE.search(str(key)):
            out[key] = "***"
        elif isinstance(value, str) and len(value) > 200:
            out[key] = value[:200] + "…"
        else:
            out[key] = value
    return out


class _ArgsModel(BaseModel):
    """工具入参基类：多传字段一律拒绝，便于模型得到明确的纠正信号。"""

    model_config = ConfigDict(extra="forbid")


class KnowledgeSearchArgs(_ArgsModel):
    question: str = Field(..., min_length=1, max_length=500)
    top_k: int = Field(3, ge=1, le=5)


class BusinessQueryArgs(_ArgsModel):
    entity: Literal["alerts", "metrics", "production", "personnel"]
    mine_id: int | None = Field(None, ge=1)
    zone: str | None = Field(None, max_length=64)
    limit: int = Field(5, ge=1, le=20)


class WeatherQueryArgs(_ArgsModel):
    city: str = Field(..., min_length=1, max_length=64)


class SafetySummaryArgs(_ArgsModel):
    mine_id: int | None = Field(None, ge=1)


class ExternalQueryArgs(_ArgsModel):
    city: str | None = Field(None, max_length=64)
    lonlat: str | None = Field(None, max_length=64)


TOOL_ARGS_MODELS = {
    "knowledge_search": KnowledgeSearchArgs,
    "business_query": BusinessQueryArgs,
    "weather_query": WeatherQueryArgs,
    "weather_alarm_query": ExternalQueryArgs,
    "rainfall_nowcast_query": ExternalQueryArgs,
    "safety_summary": SafetySummaryArgs,
}

# 与项目一业务路由的角色守卫保持一致：
#   safety.py / personnel.py -> require_roles("admin", "safety")
#   production.py            -> require_roles("admin", "dispatcher")
# 空元组表示「所有已登录用户可用」（知识库与公共气象数据为共享资源）。
BUSINESS_ENTITY_ROLES = {
    "alerts": ("admin", "safety"),
    "metrics": ("admin", "safety"),
    "personnel": ("admin", "safety"),
    "production": ("admin", "dispatcher"),
}
TOOL_ROLES = {
    "knowledge_search": (),
    "weather_query": (),
    "weather_alarm_query": (),
    "rainfall_nowcast_query": (),
    "safety_summary": ("admin", "safety"),
    "business_query": (),
}


def check_tool_permission(name: str, args: dict, user) -> None:
    """A-04：工具访问遵守当前用户权限，与 REST 路由使用同一套角色规则。

    Agent 工具直接读 ORM、不经过业务路由，因此必须在此处补上角色校验，
    否则任意登录角色可借 business_query 读到 /safety/* 下受保护的数据。
    """
    role = getattr(user, "role", None)
    roles = TOOL_ROLES.get(name, ())
    if roles and role not in roles:
        raise ToolPermissionError(
            f"当前角色无权使用工具 {name}，允许角色：{'/'.join(roles)}；"
            "请如实告知用户权限不足，不要改用其他工具绕过"
        )
    if name == "business_query":
        entity = args.get("entity")
        allowed = BUSINESS_ENTITY_ROLES.get(entity, ())
        if allowed and role not in allowed:
            raise ToolPermissionError(
                f"当前角色无权查询业务对象 {entity}，允许角色：{'/'.join(allowed)}；"
                "请如实告知用户权限不足，不要改用其他工具绕过"
            )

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
    {
        "type": "function",
        "function": {
            "name": "weather_alarm_query",
            "description": (
                "查询指定城市/矿区当前生效中的气象灾害预警（APISpace 天气预警接口，"
                "原始数据来自国家预警中心，覆盖暴雨、山洪、地质灾害、城市内涝、雷电、大风等 46 类）。"
                "凡涉及矿井防汛、暴雨停工、边坡与露天作业风险、是否需要撤人，"
                "或问「有没有预警/预警信号」时必须调用本工具；它与 weather_query 不同，"
                "weather_query 只返回实时气温风力，本工具返回官方发布的灾害预警信号。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "城市名（中文或拼音），如'太原'、'鄂尔多斯'；与 lonlat 二选一",
                    },
                    "lonlat": {
                        "type": "string",
                        "description": "可选，经度,纬度，如 '112.55,37.87'；提供时优先使用",
                    },
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "rainfall_nowcast_query",
            "description": (
                "查询指定城市/矿区未来 2 小时内分钟级、公里级降水预报"
                "（APISpace 分钟级降水预报接口，返回降水结论与分时序列）。"
                "凡涉及短时强降水、暴雨来临时间、矿井防汛、井口排水、"
                "露天作业窗口、要不要暂缓下井或停工时必须调用本工具；"
                "它与 weather_alarm_query 不同：后者查已发布的官方预警信号，"
                "本工具查未来 2 小时会不会下雨、雨何时变大何时停。"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {
                        "type": "string",
                        "description": "城市名（中文或拼音），如'太原'；与 lonlat 二选一",
                    },
                    "lonlat": {
                        "type": "string",
                        "description": "可选，经度,纬度，如 '112.55,37.87'；提供时优先使用",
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

    raise ToolError(
        f"未知的业务对象：{entity}。可选值：alerts / metrics / production / personnel。"
    )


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
        raise ToolError("未提供城市名，无法查询天气，请向用户询问城市名后再试。")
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
            raise ToolError(f"未找到城市「{city}」的地理信息，请确认城市名后重试。")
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
            raise ToolError(f"「{loc.get('name', city)}」天气数据暂不可用。")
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
    except ToolError:
        raise
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"天气查询失败：{e}。请如实告知用户暂时无法获取天气数据。") from e


# ---------------------------------------------------------------------------
# 外部工具二/三：APISpace 天气预警 + 分钟级降水预报（项目三 A-01 外部信息查询）
# 城市名先经 Open-Meteo 地理编码转经纬度，再调 APISpace；零 Key 时明确报错
# ---------------------------------------------------------------------------
_LONLAT_RE = re.compile(r"-?\d+(?:\.\d+)?\s*,\s*-?\d+(?:\.\d+)?")


def _geocode_city(city: str) -> dict | None:
    """城市名 → 经纬度（复用 weather_query 使用的 Open-Meteo 地理编码公共接口）。"""
    import urllib.parse
    import urllib.request

    url = (
        "https://geocoding-api.open-meteo.com/v1/search?name="
        + urllib.parse.quote(city)
        + "&count=1&language=zh&format=json"
    )
    with urllib.request.urlopen(url, timeout=10) as resp:
        geo = json.loads(resp.read().decode("utf-8"))
    results = geo.get("results") or []
    return results[0] if results else None


def _resolve_lonlat(city: str, lonlat: str) -> tuple[str, str]:
    """返回 (lonlat 查询串, 位置显示名)；参数不合法或地理编码失败一律抛 ToolError。"""
    lonlat = (lonlat or "").strip()
    if lonlat:
        if not _LONLAT_RE.fullmatch(lonlat):
            raise ToolError("经纬度格式不合法，应为 '经度,纬度'，如 '112.55,37.87'。")
        return lonlat.replace(" ", ""), lonlat
    city = (city or "").strip()
    if not city:
        raise ToolError("请提供城市名或经纬度（格式：经度,纬度）后再查询，必要时向用户请求补充信息。")
    try:
        loc = _geocode_city(city)
    except Exception as e:  # noqa: BLE001
        raise ToolError(f"城市地理编码失败：{e}。请确认城市名或改传 lonlat 参数。") from e
    if not loc:
        raise ToolError(f"未找到城市「{city}」的地理信息，请确认城市名或改传 lonlat 参数。")
    region = " · ".join(part for part in (loc.get("admin1", ""), loc.get("country", "")) if part)
    name = str(loc.get("name", city))
    place = f"{name}（{region}）" if region else name
    return f"{loc['longitude']},{loc['latitude']}", place


@observe(name="weather_alarm_query", run_type="tool")
def _weather_alarm_query(city: str = "", lonlat: str = "") -> str:
    """APISpace 天气预警：暴雨/山洪/地质灾害等官方预警，用于矿井防汛与停工决策。"""
    lonlat_value, place = _resolve_lonlat(city, lonlat)
    try:
        data = apispace.get("weather_alarm", lonlat=lonlat_value)
    except Exception as e:  # noqa: BLE001
        raise ToolError(
            f"天气预警查询失败：{e}。请如实告知用户暂未取到预警数据，不要判断为「无预警」。"
        ) from e

    rows = apispace.find_list(data)
    if rows is None:
        message = data.get("message") or data.get("msg") or ""
        if message:
            raise ToolError(f"天气预警接口返回：{message}。请如实告知用户本次查询未成功。")
        raise ToolError(
            f"天气预警接口返回结构无法识别，原始返回：{json.dumps(data, ensure_ascii=False)[:600]}"
        )
    if not rows:
        return (
            f"{place} 当前无生效中的气象灾害预警（APISpace 天气预警接口 / 国家预警中心数据）。\n"
            f"- 查询位置：{lonlat_value}\n"
            "- 注意：「无生效预警」只代表当前没有发布中的预警信号，"
            "仍应结合 weather_query 实时天气与 business_query 本地监测指标判断。"
        )

    lines = [f"{place} 当前生效气象灾害预警（共 {len(rows)} 条，APISpace / 国家预警中心）："]
    for row in rows[:8]:
        if not isinstance(row, dict):
            lines.append(f"- {str(row)[:120]}")
            continue
        title = apispace.pick(row, "title", "headline", "alarm_title", "name", "content", default="未命名预警")
        kind = apispace.pick(row, "type", "alarm_type", "category", "event")
        level = apispace.pick(row, "level", "severity", "alarm_level", "grade", "color")
        pub = apispace.pick(row, "publish_time", "issuetime", "issue_time", "pub_time", "time", "effective")
        meta = " / ".join(part for part in (kind, level, pub) if part)
        lines.append(f"- {title}" + (f"（{meta}）" if meta else ""))

    blob = json.dumps(rows, ensure_ascii=False)
    risky = [
        word for word in ("暴雨", "山洪", "地质", "洪涝", "内涝", "洪水", "台风", "雷电", "大风", "暴雪", "滑坡", "泥石流")
        if word in blob
    ]
    if risky:
        lines.append(f"- 涉及矿井防汛/边坡/露天作业风险：{'、'.join(risky)}")
        lines.append(
            "- 建议：核对矿井排水系统、井口标高与边坡监测，必要时停止露天及受水害威胁区域作业；"
            "具体处置条号请调用 knowledge_search 检索规程依据。"
        )
    lines.append("- 数据来源：APISpace「天气预警」接口，预警原始数据来自国家预警中心。")
    return "\n".join(lines)


@observe(name="rainfall_nowcast_query", run_type="tool")
def _rainfall_nowcast_query(city: str = "", lonlat: str = "") -> str:
    """APISpace 分钟级降水预报：未来 2 小时降水，用于矿井防汛与作业窗口判断。"""
    lonlat_value, place = _resolve_lonlat(city, lonlat)
    try:
        data = apispace.get("rainfall_nowcast", lonlat=lonlat_value)
    except Exception as e:  # noqa: BLE001
        raise ToolError(
            f"降水预报查询失败：{e}。请如实告知用户暂未取到预报，不要说成「不会下雨」。"
        ) from e

    if str(data.get("status", "0")) not in ("0", "200", "success", "ok"):
        message = (
            data.get("msg_zh") or data.get("msg") or data.get("message")
            or json.dumps(data, ensure_ascii=False)[:300]
        )
        raise ToolError(f"降水预报接口返回：{message}。请如实告知用户本次查询未成功。")

    result = data.get("result") or {}
    if not isinstance(result, dict):
        raise ToolError(
            f"降水预报接口返回结构无法识别，原始返回：{json.dumps(data, ensure_ascii=False)[:600]}"
        )
    text = apispace.pick(result, "text")
    msg = apispace.pick(result, "msg")
    series = result.get("series") or []
    start = apispace.pick(result, "startTime", "start_time")
    end = apispace.pick(result, "endTime", "end_time")

    lines = [
        f"{place} 未来 2 小时分钟级降水预报（APISpace）：",
        f"- 降水结论：{text or '接口未提供'}",
        f"- 说明：{msg or '接口未提供'}",
    ]
    if start or end:
        lines.append(f"- 预报时段：{start or '?'} ~ {end or '?'}")
    if isinstance(series, list) and series:
        preview = "、".join(json.dumps(item, ensure_ascii=False)[:60] for item in series[:5])
        lines.append(f"- 分时序列（共 {len(series)} 段，展示前 {min(len(series), 5)} 段）：{preview}")
    else:
        lines.append("- 分时序列：无（该时段无降水记录）")
    lines.append(f"- 查询位置：{lonlat_value}")

    label = text + msg
    has_rain = bool(series) or (
        any(word in text for word in ("雨", "雪", "雹", "降水")) and "不会" not in label
    )
    if has_rain:
        lines.append(
            "- 提示：未来 2 小时有降水，需关注井口防洪、排水系统与边坡稳定，"
            "必要时暂缓露天及受水害威胁区域作业；具体处置条号请调用 knowledge_search 检索规程依据。"
        )
    else:
        lines.append(
            "- 提示：当前短时无降水，仍应结合 weather_alarm_query 的生效预警"
            "与 business_query 的井下监测指标综合判断。"
        )
    lines.append("- 数据来源：APISpace「分钟级降水预报」接口（公里级 / 分钟级）。")
    return "\n".join(lines)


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
def call_tool(name: str, arguments: str | dict, user, db: Session) -> ToolResult:
    """执行一个工具调用，返回结构化 ToolResult（A-04 / A-06 / A-07）。

    流程：解析参数 → Pydantic 强校验 → 角色与实体权限校验 → 真实执行 → 长度截断。
    任何失败都置 ok=False，错误文本仍回灌给模型由其决定换工具或如实作答；
    绝不抛 500，也绝不把失败标成成功。
    """
    try:
        if isinstance(arguments, str):
            args = json.loads(arguments) if arguments.strip() else {}
        else:
            args = dict(arguments or {})
        if not isinstance(args, dict):
            raise ToolError("工具参数格式错误：arguments 必须是 JSON 对象。")

        model_cls = TOOL_ARGS_MODELS.get(name)
        if model_cls is None:
            raise ToolError(f"不存在的工具：{name}。可用工具：{', '.join(TOOL_ARGS_MODELS)}")
        try:
            validated = model_cls.model_validate(args)
        except ValidationError as e:
            raise ToolError(
                f"工具参数不合法：{_brief_validation(e)}；请按工具 schema 修正后重试"
            ) from e
        clean = validated.model_dump(exclude_none=True)

        # A-04：与项目一 REST 路由一致的角色校验，必须发生在真实读库之前
        check_tool_permission(name, clean, user)

        citations: list[dict] = []
        if name == "knowledge_search":
            content, citations = _knowledge_search(db, **clean)
        elif name == "business_query":
            content = _business_query(db, user, **clean)
        elif name == "weather_query":
            content = _weather_query(**clean)
        elif name == "weather_alarm_query":
            content = _weather_alarm_query(**clean)
        elif name == "rainfall_nowcast_query":
            content = _rainfall_nowcast_query(**clean)
        elif name == "safety_summary":
            content = _safety_summary(db, user, **clean)
        else:  # pragma: no cover - TOOL_ARGS_MODELS 已覆盖
            raise ToolError(f"不存在的工具：{name}")

        if len(content) > MAX_TOOL_RESULT_CHARS:
            content = content[:MAX_TOOL_RESULT_CHARS] + (
                f"\n…（结果过长已截断，原长 {len(content)} 字符）"
            )
        return ToolResult(ok=True, content=content, citations=citations)
    except ToolError as e:
        return ToolResult(ok=False, content=str(e), error=str(e))
    except Exception as e:  # noqa: BLE001
        msg = f"工具执行失败：{e}。请检查参数后重试，或如实告知用户无法获取该数据。"
        return ToolResult(ok=False, content=msg, error=msg)


def _brief_validation(exc: ValidationError) -> str:
    """把 Pydantic 校验错误压成一句可读提示（不含堆栈与输入值）。"""
    parts = []
    for err in exc.errors()[:3]:
        loc = ".".join(str(x) for x in err.get("loc", ()))
        parts.append(f"{loc}: {err.get('msg', '不合法')}")
    return "；".join(parts)
