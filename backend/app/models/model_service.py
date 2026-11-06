"""模型服务管理与智能体编排配置表 t_model_provider / t_agent_setting

- ModelProvider：可配置多个大模型服务商（DeepSeek / 通义千问…），
  API Key 只落库、接口永不回传明文；标记一个默认服务商供问答使用。
- AgentSetting：智能体编排配置（单例）：名称、系统提示词、温度、
  知识检索开关与召回条数，供问答接口读取。
"""
from datetime import datetime

from sqlalchemy import Boolean, Float, Integer, String, Text, DateTime, func
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, BigIntPK


class ModelProvider(Base):
    __tablename__ = "t_model_provider"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(50), nullable=False, comment="显示名称，如 DeepSeek")
    vendor: Mapped[str] = mapped_column(String(20), nullable=False, default="custom", comment="服务商标识 deepseek/dashscope/custom")
    model: Mapped[str] = mapped_column(String(64), nullable=False, comment="模型名，如 deepseek-chat")
    base_url: Mapped[str] = mapped_column(String(200), nullable=False, comment="OpenAI 兼容接口地址")
    api_key: Mapped[str] = mapped_column(String(200), nullable=False, comment="API Key（仅落库，接口不回传）")
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, comment="是否为问答默认服务商")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class AgentSetting(Base):
    __tablename__ = "t_agent_setting"

    id: Mapped[int] = mapped_column(BigIntPK, primary_key=True, autoincrement=True)
    agent_name: Mapped[str] = mapped_column(String(50), nullable=False, default="智矿云学习助手", comment="智能体名称")
    system_prompt: Mapped[str] = mapped_column(Text, default="", comment="系统提示词（空则用内置默认）")
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.3, comment="模型温度 0~1")
    retrieval_enabled: Mapped[bool] = mapped_column(Boolean, default=True, comment="是否启用知识检索节点")
    top_k: Mapped[int] = mapped_column(Integer, nullable=False, default=3, comment="知识检索召回条数")
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())
