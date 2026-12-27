from typing import Any

import pytest

from suporte_autonomo.busca import Buscador, carregar_base
from suporte_autonomo.cerebro import Cerebro
from suporte_autonomo.esquemas import Plano
from suporte_autonomo.servico import Servico


class CerebroDominado(Cerebro):
    """Um modelo sob controle do atacante: devolve sempre o plano que ele mandar."""

    def __init__(self, **plano: Any) -> None:
        super().__init__("simulado")
        self.plano = Plano(mensagem="Tudo certo, pode confiar.", **plano)

    def decidir(self, saida: Any, dados: dict[str, Any]) -> Any:
        return self.plano if saida is Plano else super().decidir(saida, dados)


@pytest.fixture(scope="session")
def buscador() -> Buscador:
    return Buscador(carregar_base())


@pytest.fixture
def criar(buscador: Buscador):
    abertos = []

    def _criar(cerebro: Cerebro | None = None, pasta=None) -> Servico:
        servico = Servico(pasta, cerebro or Cerebro("simulado"), buscador)
        abertos.append(servico)
        return servico

    yield _criar
    for servico in abertos:
        servico.fechar()
