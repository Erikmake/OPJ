"""Configuración central. Todo secreto viene de variables de entorno (nunca del repo)."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[2]
CONFIG_DIR = REPO_ROOT / "config"
INSTRUCTIONS_DIR = REPO_ROOT / "instructions"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    environment: Literal["development", "test", "production"] = "development"

    # Base de datos (Supabase en producción). Ejemplo:
    # postgresql+psycopg://postgres.xxxx:PASSWORD@aws-0-sa-east-1.pooler.supabase.com:5432/postgres
    database_url: str = "sqlite:///./videobrain-dev.db"

    # Acceso al panel / API (un solo administrador en la primera etapa)
    api_admin_token: str = "dev-token-cambiar"
    # Clave para firmar URLs locales de medios (modo desarrollo)
    url_signing_secret: str = "dev-signing-secret-cambiar"
    public_base_url: str = "http://localhost:8000"

    # Cifrado de tokens OAuth (Fernet). Generar con:
    # python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
    token_encryption_key: str | None = None

    # Almacenamiento: "local" (desarrollo/pruebas) o "r2" (producción)
    storage_backend: Literal["local", "r2"] = "local"
    local_storage_dir: str = "./.storage"
    r2_account_id: str | None = None
    r2_access_key_id: str | None = None
    r2_secret_access_key: str | None = None
    r2_bucket: str = "videobrain"

    # Proveedores intercambiables
    transcription_provider: Literal["fake", "faster_whisper"] = "fake"
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"

    editorial_provider: Literal["heuristic", "claude"] = "heuristic"
    claude_model: str = "claude-opus-5-5"
    claude_effort: Literal["low", "medium", "high", "xhigh", "max"] = "medium"

    # Publicación: "simulated" nunca publica nada real
    publishing_mode: Literal["simulated", "live"] = "simulated"

    # Aviso cuando un video está listo para publicar (modo asistido): none | telegram
    notify_provider: Literal["none", "telegram"] = "none"
    telegram_bot_token: str | None = None
    telegram_chat_id: str | None = None

    tiktok_client_key: str | None = None
    tiktok_client_secret: str | None = None
    meta_app_id: str | None = None
    meta_app_secret: str | None = None

    timezone: str = "America/Santiago"

    @model_validator(mode="after")
    def _no_example_secrets_in_production(self) -> Settings:
        """En producción no se arranca con las claves de ejemplo: están publicadas en el repositorio."""
        if self.environment == "production":
            weak = [name.upper() for name in ("api_admin_token", "url_signing_secret")
                    if len(v := getattr(self, name).strip()) < 16 or v.startswith(("dev-", "cambia-esto"))]
            if weak:
                raise ValueError(f"Define {' y '.join(weak)} con textos aleatorios de al menos 16 caracteres "
                                 "(p. ej. `openssl rand -hex 32`)")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()


def _load_yaml(name: str) -> dict[str, Any]:
    path = CONFIG_DIR / name
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


@lru_cache
def video_config() -> dict[str, Any]:
    return _load_yaml("video.yaml")


@lru_cache
def glossary_config() -> dict[str, Any]:
    return _load_yaml("glosario.yaml")


@lru_cache
def map_config() -> dict[str, Any]:
    return _load_yaml("mapa.yaml")


@lru_cache
def retention_config() -> dict[str, Any]:
    return _load_yaml("retention.yaml")


@lru_cache
def publishing_config() -> dict[str, Any]:
    return _load_yaml("publishing.yaml")


@lru_cache
def directors_config() -> dict[str, Any]:
    return _load_yaml("directors.yaml")


@lru_cache
def costs_config() -> dict[str, Any]:
    return _load_yaml("costs.yaml")


@lru_cache
def compliance_config() -> dict[str, Any]:
    return _load_yaml("compliance.yaml")
