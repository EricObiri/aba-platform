"""Runtime configuration, read from environment variables (or a .env file next to the app)."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="ABA_", extra="ignore")

    env: str = "dev"  # dev | staging | production
    database_url: str = "postgresql+psycopg://aba:aba@localhost:5432/aba"

    # Auth: "dev" trusts the X-Dev-User header (local only); "cognito" verifies Cognito ID/access tokens.
    auth_mode: str = "dev"
    cognito_region: str = "eu-west-2"
    cognito_user_pool_id: str = ""
    cognito_app_client_id: str = ""

    # Secret mixed into pickup-code hashes. Must be set to a long random value outside dev.
    code_pepper: str = "dev-only-pepper-change-me"

    # Signs rider-app sessions. Must be set to a long random value outside dev.
    rider_token_secret: str = "dev-only-rider-secret-change-me"
    rider_session_days: int = 30

    # Google Routes API key. Without it, distances are estimated from straight-line distance.
    google_maps_api_key: str = ""

    # Comma-separated origins allowed to call the API from a browser.
    cors_origins: str = "http://localhost:5173"

    # Dev convenience: move seeded vehicles around Accra so the live map has something to show.
    simulate_fleet: bool = False

    timezone: str = "Africa/Accra"


@lru_cache
def get_settings() -> Settings:
    return Settings()
