"""Formatos trocados entre as etapas. O modelo só pode responder dentro deles."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Situacao(StrEnum):
    RESOLVIDO = "resolvido"
    ORIENTADO = "orientado"
    AGUARDANDO = "aguardando_aprovacao"
    RECUSADO = "recusado"
    ESCALADO = "escalado"


class Chamado(BaseModel):
    solicitante: str = Field(min_length=1, max_length=40, description="Login de quem abriu")
    texto: str = Field(min_length=5, max_length=2000)


class Triagem(BaseModel):
    """Entendimento inicial do chamado."""

    urgencia: Literal["baixa", "media", "alta"]
    consulta: str = Field(min_length=3, max_length=300, description="Texto para buscar na base")


class Relevancia(BaseModel):
    """Artigos que realmente tratam do problema relatado."""

    artigos: list[str] = Field(description="Ids dos artigos úteis. Vazio se nenhum servir")


class Reescrita(BaseModel):
    """Nova consulta, com os termos técnicos que a base usaria."""

    consulta: str = Field(min_length=3, max_length=300)


class Plano(BaseModel):
    """O que fazer com o chamado."""

    decisao: Literal["agir", "orientar", "escalar"]
    artigo: str | None = Field(default=None, description="Id do artigo que justifica a decisão")
    acao: str | None = Field(default=None, description="Nome da ação, quando a decisão é agir")
    alvo: str | None = Field(
        default=None, description="Sistema, impressora, pasta ou software, se a ação exigir"
    )
    mensagem: str = Field(min_length=5, max_length=800, description="Texto para o solicitante")
