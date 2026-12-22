from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    database_url: str = "sqlite:///./twiggy.db"
    sim_time_scale: float = 1.0
    render_external_hostname: str = ""
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    groq_api_key: str = ""
    groq_model: str = "openai/gpt-oss-120b"

    groq_fallback_models: str = "openai/gpt-oss-20b"
    user_turns_per_minute: int = 10
    global_turns_per_minute: int = 45


settings = Settings()
