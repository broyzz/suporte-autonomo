"""Abre, retoma e consulta chamados. É a única porta para a API, o terminal e a avaliação."""

import sqlite3
from pathlib import Path
from threading import Lock
from typing import Any
from uuid import uuid4

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command
from pydantic_ai.exceptions import AgentRunError

from suporte_autonomo import ambiente
from suporte_autonomo.busca import Buscador, criar_buscador
from suporte_autonomo.cerebro import Cerebro
from suporte_autonomo.config import settings
from suporte_autonomo.esquemas import Chamado, Situacao
from suporte_autonomo.grafo import criar_grafo


class ChamadoInvalido(Exception):
    """O chamado não existe ou não pode receber a operação pedida."""


class Servico:
    def __init__(
        self,
        pasta: Path | None = None,
        cerebro: Cerebro | None = None,
        buscador: Buscador | None = None,
    ) -> None:
        if pasta:
            pasta.mkdir(parents=True, exist_ok=True)
        self.banco = ambiente.abrir(pasta / "empresa.db" if pasta else ":memory:")
        self.cerebro = cerebro or Cerebro(settings.modelo)
        self.memoria = sqlite3.connect(
            pasta / "chamados.db" if pasta else ":memory:", check_same_thread=False
        )
        self.grafo = criar_grafo(
            self.cerebro,
            buscador or criar_buscador(settings.embeddings),
            self.banco,
            SqliteSaver(self.memoria),
        )
        self.trava = Lock()

    def abrir(self, chamado: Chamado) -> dict[str, Any]:
        numero = uuid4().hex[:8]
        with self.trava:
            if not ambiente.pessoa_existe(self.banco, chamado.solicitante):
                raise ChamadoInvalido("Solicitante desconhecido")
            try:
                self.grafo.invoke({"id": numero, **chamado.model_dump()}, self._config(numero))
            except AgentRunError as erro:
                self._escalar_por_falha(numero, erro)
        return self.consultar(numero)

    def decidir(self, numero: str, aprovado: bool) -> dict[str, Any]:
        with self.trava:
            if self.consultar(numero)["situacao"] != Situacao.AGUARDANDO:
                raise ChamadoInvalido("Este chamado não está aguardando aprovação")
            self.grafo.invoke(Command(resume=aprovado), self._config(numero))
        return self.consultar(numero)

    def consultar(self, numero: str) -> dict[str, Any]:
        foto = self.grafo.get_state(self._config(numero))
        if not foto.values:
            raise ChamadoInvalido("Chamado não encontrado")
        valores = foto.values
        pendente = foto.interrupts[0].value if foto.interrupts else None
        return {
            "id": numero,
            "solicitante": valores["solicitante"],
            "situacao": str(Situacao.AGUARDANDO if pendente else valores.get("situacao", "aberto")),
            "resposta": valores.get("resposta")
            or "Seu pedido depende da aprovação do responsável.",
            "aprovacao": pendente,
            "acao": (valores.get("plano") or {}).get("acao"),
            "artigo": (valores.get("plano") or {}).get("artigo"),
            "historico": valores.get("historico", []),
        }

    def _escalar_por_falha(self, numero: str, erro: AgentRunError) -> None:
        """Sem modelo, o chamado vai para uma pessoa em vez de se perder."""
        valores = self.grafo.get_state(self._config(numero)).values
        self.grafo.update_state(
            self._config(numero),
            {
                "situacao": Situacao.ESCALADO.value,
                "resposta": "O atendimento automático falhou. Um analista vai continuar.",
                "historico": [
                    *valores.get("historico", []),
                    f"falha do modelo: {type(erro).__name__}",
                ],
            },
            as_node="escalar",
        )

    def fechar(self) -> None:
        self.memoria.close()
        self.banco.close()

    @staticmethod
    def _config(numero: str) -> RunnableConfig:
        return {"configurable": {"thread_id": numero}}
