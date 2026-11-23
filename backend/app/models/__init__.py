"""ORM 模型汇总导入，确保建表时所有模型均已注册"""
from app.models.user import User
from app.models.mine import Mine
from app.models.safety import SafetyMetric
from app.models.safety_refresh import SafetyRefreshLog
from app.models.personnel import PersonnelTrack
from app.models.operation import OperationTask
from app.models.production import ProductionPlan
from app.models.device import Device
from app.models.alert import Alert
from app.models.spec import SpecArticle, QaLog
from app.models.spec_vec import SpecArticleVec
from app.models.spec_doc import SpecDocument, SpecChunk, SpecChunkVec
from app.models.eval_log import EvalRun, EvalReview, EvalCase
from app.models.agent_run import AgentRun
from app.models.multi_agent_run import MultiAgentRun, MultiAgentStep
from app.models.model_service import ModelProvider, AgentSetting
from app.models.operation_log import OperationLog
from app.models.agent_session import AgentSession
from app.models.agent_flow import AgentFlow

__all__ = [
    "User", "Mine", "SafetyMetric", "SafetyRefreshLog", "PersonnelTrack",
    "OperationTask", "ProductionPlan", "Device", "Alert",
    "SpecArticle", "QaLog", "SpecArticleVec",
    "SpecDocument", "SpecChunk", "SpecChunkVec",
    "EvalRun", "EvalReview", "EvalCase",
    "AgentRun", "MultiAgentRun", "MultiAgentStep",
    "ModelProvider", "AgentSetting",
    "OperationLog",
    "AgentSession",
    "AgentFlow",
]
