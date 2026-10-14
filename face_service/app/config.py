from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """face_service sozlamalari — muhit o'zgaruvchilaridan (docker-compose `backend/.env` dan uzatadi)."""

    model_config = SettingsConfigDict(extra="ignore")

    face_service_token: str = ""
    face_model_name: str = "buffalo_l"
    face_model_root: str = "/opt/insightface"
    face_det_size: int = 320
    face_min_size_px: int = 80
    face_max_upload_mb: int = 5


@lru_cache
def get_settings() -> Settings:
    return Settings()
