from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", ".env.local", ".env.ans.local"), extra="ignore", env_ignore_empty=True
    )
    database_url: str = "postgresql+psycopg://carepath:carepath@127.0.0.1:5432/carepath"
    public_app_origin: str = "https://app.trycarepath.us"
    public_api_origin: str = "https://api.trycarepath.us"
    medplum_base_url: str = ""
    medplum_project_id: str = ""
    public_webhook_url: str = ""
    medplum_client_id: str = ""
    medplum_client_secret: str = ""
    webhook_secret: str = ""
    staff_token: str = ""
    session_secret: str = ""
    worker_enabled: bool = True
    reconciliation_seconds: int = 30
    ans_mode: str = "disabled"
    advocate_provider: str = "deterministic"
    openai_api_key: str = ""
    gemini_api_key: str = ""
    advocate_model: str = "gpt-4.1-mini"
    advocate_timeout_seconds: float = 15
    advocate_provider_url: str = ""
    advocate_provider_token: str = ""
    advocate_service_token: str = ""
    specialist_service_token: str = ""
    hcp_staff_token: str = ""
    fixture_specialist_url: str = ""
    ans_base_url: str = "https://api.godaddy.com"
    ans_advocate_agent_id: str = "71b0fac4-44bd-4264-907c-6fe8d85d2e72"
    ans_specialist_agent_id: str = "bf63f0ae-1836-4d38-925c-be7186701ea4"
    ans_api_key: str = ""
    ans_api_secret: str = ""
    ans_oauth_token: str = ""
    ans_executable: str = ""
    advocate_host: str = "advocate.trycarepath.us"
    specialist_host: str = "specialist.trycarepath.us"


@lru_cache
def settings():
    return Settings()
