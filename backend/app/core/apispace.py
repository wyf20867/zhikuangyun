"""APISpace 外部数据服务客户端（Agent 两个外部工具共用）。

两个接口均为只读 GET，鉴权头 X-APISpace-Token + Authorization-Type: apikey。
密钥只从配置读取（APISPACE_TOKEN，见 backend/.env.example），不写入代码与仓库。
未配置密钥时抛出明确异常，由工具转成错误文本回灌给模型，绝不伪造数据（A-06）。
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from app.config import settings

GATEWAY = "https://eolink.o.apispace.com"
TIMEOUT = 10

# 与煤矿安全生产相关的只读接口（均提供免费额度，需分别订阅）
ENDPOINTS = {
    # 天气预警：国家预警中心数据，含暴雨/山洪/地质灾害/雷电/大风等 46 类预警
    "weather_alarm": "/467456/weather/v001/alarm",
    # 分钟级降水预报：未来 2 小时公里级/分钟级降水，用于矿井防汛与作业窗口判断
    "rainfall_nowcast": "/678678/high_res/v001/nowcasting",
    # 空气质量（账号订阅后即可启用，当前账号返回 10001「尚未购买该 API」）
    "air_quality": "/34324/air/v001/aqi",
}


def configured() -> bool:
    return bool((settings.APISPACE_TOKEN or "").strip())


def get(endpoint: str, **params) -> dict:
    """发起一次 APISpace GET 请求，返回解析后的 JSON 对象。"""
    token = (settings.APISPACE_TOKEN or "").strip()
    if not token:
        raise RuntimeError(
            "未配置 APISPACE_TOKEN：请在 APISpace 订阅「天气预警」与「分钟级降水预报」，"
            "并把 API Key 填入 backend/.env 后重启服务"
        )
    path = ENDPOINTS.get(endpoint)
    if not path:
        raise RuntimeError(f"未知的 APISpace 接口：{endpoint}")

    query = urllib.parse.urlencode(
        {key: value for key, value in params.items() if value not in (None, "")}
    )
    request = urllib.request.Request(
        f"{GATEWAY}{path}?{query}",
        headers={
            "X-APISpace-Token": token,
            "Authorization-Type": "apikey",
            "Accept": "application/json",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            raw = response.read().decode("utf-8", "ignore")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")[:400]
        try:
            body = json.loads(detail)
            detail = body.get("msg_zh") or body.get("msg") or body.get("message") or detail
        except ValueError:
            pass
        raise RuntimeError(f"APISpace 接口返回 HTTP {exc.code}：{detail}") from exc
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise RuntimeError(f"APISpace 返回非 JSON 内容：{raw[:200]}") from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"APISpace 返回结构异常：{raw[:200]}")
    return data


def find_list(
    value: Any,
    keys=("alarm", "alarms", "list", "data", "result", "results"),
    depth: int = 0,
) -> list | None:
    """容错地找出预警/记录列表（不同接口的 JSON 层级不一致）。返回 None 表示未识别。"""
    if depth > 6:
        return None
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        for key in keys:
            if key in value:
                found = find_list(value[key], keys, depth + 1)
                if found is not None:
                    return found
        for item in value.values():
            found = find_list(item, keys, depth + 1)
            if found is not None:
                return found
    return None


def find_dict(value: Any, required_keys=("aqi",), depth: int = 0) -> dict | None:
    """容错地找出包含目标字段的对象（空气质量接口字段层级不固定）。"""
    if depth > 6:
        return None
    if isinstance(value, dict):
        if any(key in value for key in required_keys):
            return value
        for item in value.values():
            found = find_dict(item, required_keys, depth + 1)
            if found is not None:
                return found
    elif isinstance(value, list):
        for item in value[:5]:
            found = find_dict(item, required_keys, depth + 1)
            if found is not None:
                return found
    return None


def pick(row: dict, *names, default: str = "") -> str:
    """按候选字段名取第一个非空值，统一转成字符串。"""
    for name in names:
        value = row.get(name)
        if value not in (None, "", [], {}):
            return str(value)
    return default
