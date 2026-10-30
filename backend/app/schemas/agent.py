"""施工规范问答助手 Schema"""
from pydantic import BaseModel, Field


class AgentAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500, description="用户问题")
    top_k: int = Field(default=3, ge=1, le=5, description="返回条文数")
