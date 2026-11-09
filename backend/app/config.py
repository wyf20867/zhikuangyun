"""智矿云后端配置"""
import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """读取 .env 文件并支持环境变量覆盖"""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # 数据库（SQLite 文件统一放在 backend/data 目录）
    DATABASE_URL: str = "sqlite:///./data/zhikuangyun.db"
    # JWT
    JWT_SECRET_KEY: str = "zhikuangyun-secret-key-2026"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    JWT_REFRESH_TOKEN_EXPIRE_MINUTES: int = 10080
    # 服务
    APP_HOST: str = "0.0.0.0"
    APP_PORT: int = 8000
    CORS_ORIGINS: str = "http://localhost:5173"

    # LangSmith 运行可观察性（可选；为空时不追踪，不影响运行）
    LANGSMITH_API_KEY: str = ""
    LANGSMITH_PROJECT: str = "智矿云-Agent"

    # APISpace 外部数据服务（Agent 的天气预警 / 分钟级降水预报两个外部工具）
    # 留空时两个工具会明确返回「未配置密钥」，不会伪造数据
    APISPACE_TOKEN: str = ""

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


settings = Settings()
