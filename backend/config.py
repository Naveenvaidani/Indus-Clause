import os
from pathlib import Path
from pydantic_settings import BaseSettings
from cryptography.fernet import Fernet


BASE_DIR = Path(__file__).resolve().parent.parent
SAMPLE_DATA_DIR = BASE_DIR / "sample_data"
STORAGE_DIR = BASE_DIR / "storage" / "encrypted_files"
KEY_FILE = BASE_DIR / ".encryption_key"


def _load_or_create_encryption_key() -> str:
    env_key = os.environ.get("ENCRYPTION_KEY", "").strip()
    if env_key:
        return env_key
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip()
    key = Fernet.generate_key().decode("utf-8")
    KEY_FILE.write_text(key, encoding="utf-8")
    return key


class Settings(BaseSettings):
    database_url: str = f"sqlite:///{(BASE_DIR / 'pramaan.db').as_posix()}"
    secret_key: str = "dev-secret-key-change-in-production-32bytes"
    encryption_key: str = _load_or_create_encryption_key()
    ai_mode: str = "demo"  # "demo" or "ollama"
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2"
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    access_token_expire_minutes: int = 720
    max_upload_bytes: int = 25 * 1024 * 1024  # 25 MB

    class Config:
        env_file = str(BASE_DIR / ".env")
        extra = "ignore"


settings = Settings()
STORAGE_DIR.mkdir(parents=True, exist_ok=True)
