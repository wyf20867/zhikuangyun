"""MCP 原语注册表：tools / resources / resource templates / prompts。

工具描述不重复手写，直接从项目三 `TOOL_SCHEMAS` 转换，保证 MCP 与本地工具层
永远是同一套 6 个工具、同一套参数 schema（避免两套口径漂移）。
"""
from __future__ import annotations

from app.core.tools import TOOL_SCHEMAS
from app.mcp.protocol import openai_schemas_to_mcp

MCP_TOOLS: list[dict] = openai_schemas_to_mcp(TOOL_SCHEMAS)
MCP_TOOL_NAMES: list[str] = [t["name"] for t in MCP_TOOLS]

RESOURCES: list[dict] = [
    {
        "uri": "zk://schema/tables",
        "name": "数据库表结构",
        "description": "项目全部 ORM 表与字段名（只读、不含数据，供模型写查询或理解数据模型）",
        "mimeType": "application/json",
    },
    {
        "uri": "zk://knowledge/stats",
        "name": "知识库概览",
        "description": "内置规程条文、上传资料、分块与向量数量统计",
        "mimeType": "application/json",
    },
    {
        "uri": "zk://agent/latest-run",
        "name": "最近一次智能体运行",
        "description": "最近一次 ReAct 问答的状态、工具调用链与终止原因（脱敏）",
        "mimeType": "application/json",
    },
    {
        "uri": "zk://safety/overview",
        "name": "安全态势概览",
        "description": "未处理报警分级统计、监测指标数量与超限记录数",
        "mimeType": "application/json",
    },
    {
        "uri": "zk://agent/settings",
        "name": "智能体编排配置",
        "description": "当前智能体名称、温度、Top-K、检索开关与系统提示词摘要",
        "mimeType": "application/json",
    },
    {
        "uri": "zk://mcp/capabilities",
        "name": "MCP 能力声明",
        "description": "本 Server 支持的能力、协议版本与传输方式",
        "mimeType": "application/json",
    },
]

RESOURCE_TEMPLATES: list[dict] = [
    {
        "uriTemplate": "zk://docs/{doc_id}",
        "name": "上传资料分块正文",
        "description": "按 t_spec_document.id 读取该资料的前若干分块正文（最多 20 段）",
        "mimeType": "text/plain",
    },
    {
        "uriTemplate": "zk://tools/{tool_name}",
        "name": "工具参数结构",
        "description": "按工具名读取 MCP 工具的完整 inputSchema",
        "mimeType": "application/json",
    },
]

PROMPTS: list[dict] = [
    {
        "name": "safety-disposal",
        "description": "瓦斯/一氧化碳超限报警的规程处置研判提示词",
        "arguments": [
            {"name": "alarm_type", "description": "报警类型，如 瓦斯超限", "required": True},
            {"name": "mine", "description": "矿山名称或编号，可留空", "required": False},
        ],
    },
    {
        "name": "shift-handover",
        "description": "交接班风险提示与日报生成提示词",
        "arguments": [
            {"name": "mine", "description": "矿山名称或编号", "required": True},
            {"name": "date", "description": "班次日期 YYYY-MM-DD", "required": False},
        ],
    },
    {
        "name": "citation-audit",
        "description": "核查回答里的规程条号是否真有检索依据",
        "arguments": [
            {"name": "question", "description": "原始提问", "required": True},
            {"name": "answer", "description": "待核查的回答", "required": True},
        ],
    },
    {
        "name": "tool-plan",
        "description": "让模型先规划该调用哪几个 MCP 工具，再决定顺序",
        "arguments": [
            {"name": "question", "description": "用户问题", "required": True},
        ],
    },
]

# completion/complete 的候选值来源（工具名、资源 URI、提示词参数）
COMPLETION_VALUES: dict[str, list[str]] = {
    "tool_name": MCP_TOOL_NAMES,
    "resource_uri": [r["uri"] for r in RESOURCES],
    "prompt_name": [p["name"] for p in PROMPTS],
    "entity": ["alerts", "metrics", "personnel", "production"],
    "city": ["太原", "大同", "鄂尔多斯", "榆林", "徐州"],
}
