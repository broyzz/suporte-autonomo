"""API HTTP. Quem aprova usa um token diferente de quem abre o chamado."""

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from pydantic import BaseModel

from suporte_autonomo.config import settings
from suporte_autonomo.esquemas import Chamado
from suporte_autonomo.servico import ChamadoInvalido, Servico


@asynccontextmanager
async def ciclo(app: FastAPI) -> AsyncIterator[None]:
    app.state.servico = Servico(settings.pasta_dados)
    yield
    app.state.servico.fechar()


app = FastAPI(title="Suporte Autônomo", lifespan=ciclo)


def servico(request: Request) -> Servico:
    return request.app.state.servico


def aprovador(x_token: Annotated[str, Header()] = "") -> None:
    esperado = settings.token_aprovador.get_secret_value()
    if not secrets.compare_digest(x_token.encode(), esperado.encode()):
        raise HTTPException(403, "Só um aprovador pode decidir")


class Decisao(BaseModel):
    aprovado: bool


@app.post("/chamados", status_code=201)
def abrir(chamado: Chamado, s: Annotated[Servico, Depends(servico)]) -> dict[str, Any]:
    try:
        return s.abrir(chamado)
    except ChamadoInvalido as erro:
        raise HTTPException(422, str(erro)) from erro


@app.get("/chamados/{numero}")
def consultar(numero: str, s: Annotated[Servico, Depends(servico)]) -> dict[str, Any]:
    try:
        return s.consultar(numero)
    except ChamadoInvalido as erro:
        raise HTTPException(404, str(erro)) from erro


@app.post("/chamados/{numero}/decisao", dependencies=[Depends(aprovador)])
def decidir(
    numero: str, decisao: Decisao, s: Annotated[Servico, Depends(servico)]
) -> dict[str, Any]:
    try:
        return s.decidir(numero, decisao.aprovado)
    except ChamadoInvalido as erro:
        raise HTTPException(409, str(erro)) from erro
