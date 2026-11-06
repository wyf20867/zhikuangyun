"""模型服务管理与智能体编排配置（项目四向「统一维护模型与提示词」演进）

- 服务商 CRUD：API Key 只写不读（列表仅返回"密钥已保存"状态），不落日志；
- 默认服务商：问答接口优先取库内默认配置，未配置时回退 .env（平滑迁移）；
- 编排配置：单例 AgentSetting（名称/系统提示词/温度/检索开关/召回条数），
  问答接口读取后覆盖内置默认值；
- 测试连接：用该服务商自己的 Key/模型发一次最小推理验证连通性。
"""
import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.deps import get_current_user, require_roles
from app.database import get_db
from app.models.model_service import AgentSetting, ModelProvider

router = APIRouter(prefix="/model-service", tags=["模型服务管理"])

# 预置的服务商标板（前端下拉用）
VENDOR_PRESETS = {
    "deepseek": {"name": "DeepSeek", "base_url": "https://api.deepseek.com/v1", "model": "deepseek-chat"},
    "dashscope": {"name": "通义千问", "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1", "model": "qwen-plus"},
}


class ProviderIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=50, description="显示名称")
    vendor: str = Field(default="custom", max_length=20, description="服务商标识")
    model: str = Field(..., min_length=1, max_length=64, description="模型名")
    base_url: str = Field(..., min_length=1, max_length=200, description="OpenAI 兼容接口地址")
    api_key: str = Field(..., min_length=8, max_length=200, description="API Key")
    is_default: bool = Field(default=False, description="设为问答默认")


class ProviderUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=50)
    vendor: str | None = Field(default=None, max_length=20)
    model: str | None = Field(default=None, max_length=64)
    base_url: str | None = Field(default=None, max_length=200)
    api_key: str | None = Field(default=None, max_length=200, description="留空表示不修改密钥")
    is_default: bool | None = None


class SettingIn(BaseModel):
    agent_name: str = Field(default="智矿云学习助手", max_length=50)
    system_prompt: str = Field(default="", max_length=4000)
    temperature: float = Field(default=0.3, ge=0, le=1)
    retrieval_enabled: bool = Field(default=True)
    top_k: int = Field(default=3, ge=1, le=10)


def _brief(p: ModelProvider) -> dict[str, Any]:
    """列表/详情输出：永不回传 api_key 明文，只给"已保存"状态"""
    return {
        "id": p.id,
        "name": p.name,
        "vendor": p.vendor,
        "model": p.model,
        "base_url": p.base_url,
        "key_saved": bool(p.api_key),
        "is_default": bool(p.is_default),
        "enabled": bool(p.enabled),
        "created_at": p.created_at.strftime("%Y-%m-%d %H:%M:%S") if p.created_at else None,
    }


def _ensure_single_default(db: Session, provider_id: int):
    """把指定服务商设为唯一默认"""
    db.query(ModelProvider).filter(ModelProvider.is_default == True).update({"is_default": False})  # noqa: E712
    p = db.query(ModelProvider).filter(ModelProvider.id == provider_id).first()
    if p:
        p.is_default = True
    db.commit()


@router.get("/providers")
def list_providers(db: Session = Depends(get_db), _=Depends(get_current_user)):
    rows = db.query(ModelProvider).order_by(ModelProvider.is_default.desc(), ModelProvider.id).all()
    default_row = next((r for r in rows if r.is_default), None)
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "total": len(rows),
            "list": [_brief(r) for r in rows],
            "default_model": f"{default_row.name} · {default_row.model}" if default_row else None,
        },
    }


@router.post("/providers")
def create_provider(body: ProviderIn, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    p = ModelProvider(
        name=body.name, vendor=body.vendor, model=body.model,
        base_url=body.base_url, api_key=body.api_key.strip(),
        is_default=False,
    )
    db.add(p)
    db.commit()
    db.refresh(p)
    if body.is_default or db.query(ModelProvider).count() == 1:
        _ensure_single_default(db, p.id)
    return {"code": 0, "message": "ok", "data": _brief(p)}


@router.put("/providers/{provider_id}")
def update_provider(provider_id: int, body: ProviderUpdate, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    p = db.query(ModelProvider).filter(ModelProvider.id == provider_id).first()
    if not p:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="服务商不存在")
    for k, v in body.model_dump(exclude_none=True).items():
        if k == "api_key":
            v = (v or "").strip()
            if v:  # 留空=不修改密钥
                p.api_key = v
        else:
            setattr(p, k, v)
    db.commit()
    if body.is_default:
        _ensure_single_default(db, p.id)
    return {"code": 0, "message": "ok", "data": _brief(p)}


@router.delete("/providers/{provider_id}")
def delete_provider(provider_id: int, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    p = db.query(ModelProvider).filter(ModelProvider.id == provider_id).first()
    if not p:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="服务商不存在")
    was_default = p.is_default
    db.delete(p)
    db.commit()
    if was_default:
        first = db.query(ModelProvider).order_by(ModelProvider.id).first()
        if first:
            _ensure_single_default(db, first.id)
    return {"code": 0, "message": "ok", "data": {"id": provider_id}}


@router.post("/providers/{provider_id}/default")
def set_default(provider_id: int, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    p = db.query(ModelProvider).filter(ModelProvider.id == provider_id).first()
    if not p:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="服务商不存在")
    _ensure_single_default(db, provider_id)
    return {"code": 0, "message": f"已设为默认：{p.name} · {p.model}", "data": _brief(p)}


@router.post("/providers/{provider_id}/test")
async def test_provider(provider_id: int, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    """用该服务商自己的 Key/模型做一次最小推理，验证连通性"""
    p = db.query(ModelProvider).filter(ModelProvider.id == provider_id).first()
    if not p:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="服务商不存在")
    try:
        from openai import AsyncOpenAI

        client = AsyncOpenAI(api_key=p.api_key, base_url=p.base_url, timeout=20, max_retries=0)
        await asyncio.wait_for(
            client.chat.completions.create(
                model=p.model,
                messages=[{"role": "user", "content": "ok"}],
                max_tokens=1,
                stream=False,
            ),
            timeout=25,
        )
        return {"code": 0, "message": "连接成功", "data": {"status": "ok", "model": p.model}}
    except asyncio.TimeoutError:
        return {"code": 1, "message": "连接超时", "data": {"status": "error", "model": p.model}}
    except Exception as exc:  # noqa: BLE001
        return {"code": 1, "message": f"连接失败：{exc}", "data": {"status": "error", "model": p.model}}


# ---------------------------------------------------------------------------
# 智能体编排配置（单例）
# ---------------------------------------------------------------------------
@router.get("/settings")
def get_settings(db: Session = Depends(get_db), _=Depends(get_current_user)):
    s = db.query(AgentSetting).order_by(AgentSetting.id).first()
    if not s:
        s = AgentSetting()
        db.add(s)
        db.commit()
        db.refresh(s)
    return {
        "code": 0,
        "message": "ok",
        "data": {
            "agent_name": s.agent_name,
            "system_prompt": s.system_prompt,
            "temperature": s.temperature,
            "retrieval_enabled": bool(s.retrieval_enabled),
            "top_k": s.top_k,
        },
    }


@router.put("/settings")
def update_settings(body: SettingIn, db: Session = Depends(get_db), _=Depends(require_roles("admin"))):
    s = db.query(AgentSetting).order_by(AgentSetting.id).first()
    if not s:
        s = AgentSetting()
        db.add(s)
    s.agent_name = body.agent_name.strip() or "智矿云学习助手"
    s.system_prompt = body.system_prompt
    s.temperature = body.temperature
    s.retrieval_enabled = body.retrieval_enabled
    s.top_k = body.top_k
    db.commit()
    return {"code": 0, "message": "编排配置已保存", "data": {"id": s.id}}


@router.get("/vendors")
def vendor_presets(_=Depends(get_current_user)):
    """服务商标板（新增服务商表单的下拉默认值）"""
    return {"code": 0, "message": "ok", "data": {"list": VENDOR_PRESETS}}
