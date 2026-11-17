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

    # ---- 初始演示账号口令（仅 init_db 首次建库时写入；公网部署务必用环境变量覆盖）----
    # 默认值与历史保持一致，保证本地 start.bat 流程不变；线上在云托管环境变量里改掉。
    ADMIN_PASSWORD: str = "admin123"
    SAFETY_PASSWORD: str = "safety123"
    DISPATCHER_PASSWORD: str = "disp123"
    MAINTAINER_PASSWORD: str = "maint123"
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

    # ---- 安全监测数据：每日自动刷新与容量上限 ----
    # 每天按服务器本地时间自动生成一批模拟采集记录，让监测数据保持"活着"
    SAFETY_REFRESH_ENABLED: bool = True
    SAFETY_REFRESH_TIME: str = "00:05"      # HH:MM，服务器本地时间
    SAFETY_REFRESH_BATCH: int = 40          # 每个矿山每天生成的记录数
    SAFETY_METRIC_MAX_ROWS: int = 3000      # 监测记录上限，超出按采集时间删最旧的
    SAFETY_REFRESH_CATCH_UP: bool = True    # 启动时若当天已过点却未刷新，立即补跑
    # 每批挑几条改成超限数据，同步生成未处理报警，让报警列表随每日刷新一起更新
    SAFETY_REFRESH_ALERTS: int = 3          # 每批自动生成的报警条数（0=关闭）
    SAFETY_ALERT_MAX_ROWS: int = 200        # 自动报警保留上限，超出按报警时间删最旧的

    @property
    def cors_list(self) -> list[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def safety_refresh_hm(self) -> tuple[int, int]:
        """把 SAFETY_REFRESH_TIME 解析成 (时, 分)，非法配置回退到 00:05。"""
        try:
            hour, minute = (int(x) for x in self.SAFETY_REFRESH_TIME.strip().split(":"))
            if 0 <= hour <= 23 and 0 <= minute <= 59:
                return hour, minute
        except (ValueError, AttributeError):
            pass
        return 0, 5


settings = Settings()
