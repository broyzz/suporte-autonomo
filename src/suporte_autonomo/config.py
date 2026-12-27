"""Configuração lida do ambiente e do arquivo .env."""

import os
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# O Pydantic AI mostra um aviso e consulta novas versões na internet. Aqui, nenhum dos dois ajuda.
os.environ.setdefault("PYDANTIC_AI_NO_BANNER", "1")
os.environ.setdefault("PYDANTIC_AI_NO_VERSION_CHECK", "1")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    modelo: str = "simulado"
    google_api_key: SecretStr = SecretStr("")
    embeddings: Literal["nenhum", "local"] = "nenhum"
    token_aprovador: SecretStr = SecretStr("teste-aprovador")
    pasta_dados: Path = Path(".dados-locais")
    max_reescritas: int = 2
    max_planos: int = 2


settings = Settings()
if settings.google_api_key.get_secret_value():
    os.environ.setdefault("GOOGLE_API_KEY", settings.google_api_key.get_secret_value())
