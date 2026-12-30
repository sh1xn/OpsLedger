"""Environment configuration; a fixed demo clock makes the seed reproducible."""
import os
from dataclasses import dataclass, field
from datetime import date
from dotenv import load_dotenv

load_dotenv()

@dataclass(frozen=True)
class Settings:
    database_url: str = 'sqlite:///./opsledger.db'
    llm_base_url: str = 'https://api.openai.com/v1'
    llm_model: str = 'gpt-4.1-mini'
    llm_api_key: str = field(default='', repr=False)
    backup_base_url: str = 'https://generativelanguage.googleapis.com/v1beta/openai/'
    backup_model: str = ''
    backup_api_key: str = field(default='', repr=False)
    llm_rpm: int = 8
    backup_rpm: int = 4
    llm_daily_cap: int = 0
    backup_daily_cap: int = 0
    llm_input_usd: float | None = None
    llm_output_usd: float | None = None
    backup_input_usd: float | None = None
    backup_output_usd: float | None = None
    llm_timeout: float = 12.0
    require_llm: bool = False
    # 'tools' = Groq tool-calling agent; 'classic' = previous planner, for emergency rollback.
    agent_mode: str = 'tools'
    grounding_judge: bool = True
    demo_date: date = date(2026, 12, 30)
    retry_delay: float = 0.15
    secure_cookie: bool = False
    public_write_rpm: int = 180
    session_create_rpm: int = 30
    workspace_chat_rpm: int = 20
    # Explicitly passed only by the isolated PostgreSQL verifier, never from .env.
    test_schema: str | None = None

    @classmethod
    def from_env(cls):
        def price(name):
            value=os.getenv(name,'').strip()
            return max(0.0,float(value)) if value else None
        return cls(
            database_url=os.getenv('DATABASE_URL', cls.database_url),
            llm_base_url=os.getenv('LLM_BASE_URL', cls.llm_base_url),
            llm_model=os.getenv('LLM_MODEL', cls.llm_model),
            llm_api_key=os.getenv('LLM_API_KEY', ''),
            backup_base_url=os.getenv('BACKUP_LLM_BASE_URL', cls.backup_base_url),
            backup_model=os.getenv('BACKUP_LLM_MODEL',''),
            backup_api_key=os.getenv('BACKUP_LLM_API_KEY',''),
            llm_rpm=max(1,int(os.getenv('LLM_RPM','8'))),
            backup_rpm=max(1,int(os.getenv('BACKUP_LLM_RPM','4'))),
            llm_daily_cap=max(0,int(os.getenv('LLM_DAILY_CAP','0'))),
            backup_daily_cap=max(0,int(os.getenv('BACKUP_LLM_DAILY_CAP','0'))),
            llm_input_usd=price('LLM_INPUT_USD_PER_MILLION'),
            llm_output_usd=price('LLM_OUTPUT_USD_PER_MILLION'),
            backup_input_usd=price('BACKUP_INPUT_USD_PER_MILLION'),
            backup_output_usd=price('BACKUP_OUTPUT_USD_PER_MILLION'),
            llm_timeout=max(1.0,min(40.0,float(os.getenv('LLM_TIMEOUT_SECONDS','12')))),
            require_llm=os.getenv('REQUIRE_LLM', 'false').lower() == 'true',
            agent_mode='classic' if os.getenv('AGENT_MODE','tools').strip().lower()=='classic' else 'tools',
            grounding_judge=os.getenv('GROUNDING_JUDGE','true').lower()!='false',
            demo_date=date.fromisoformat(os.getenv('DEMO_DATE', '2026-12-30')),
            retry_delay=float(os.getenv('RETRY_DELAY_SECONDS', '0.15')),
            secure_cookie=os.getenv('SECURE_COOKIE', 'false').lower() == 'true',
            public_write_rpm=max(0,int(os.getenv('PUBLIC_WRITE_RPM','180'))),
            session_create_rpm=max(0,int(os.getenv('SESSION_CREATE_RPM','30'))),
            workspace_chat_rpm=max(0,int(os.getenv('WORKSPACE_CHAT_RPM','20'))),
        )
