import pytest
from fastapi.testclient import TestClient

from suporte_autonomo.config import settings
from suporte_autonomo.main import app

ERP = {"solicitante": "fabio", "texto": "O ERP mostra erro 502 para todo o setor"}


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "pasta_dados", tmp_path)
    monkeypatch.setattr(settings, "modelo", "simulado")
    monkeypatch.setattr(settings, "embeddings", "nenhum")
    with TestClient(app) as c:
        yield c


def test_abrir_aprovar_e_consultar(cliente):
    chamado = cliente.post("/chamados", json=ERP)
    assert chamado.status_code == 201
    rota = f"/chamados/{chamado.json()['id']}"
    assert cliente.post(f"{rota}/decisao", json={"aprovado": True}).status_code == 403
    token = {"X-Token": settings.token_aprovador.get_secret_value()}
    aprovado = cliente.post(f"{rota}/decisao", json={"aprovado": True}, headers=token)
    assert aprovado.json()["situacao"] == "resolvido"
    assert cliente.get(rota).json()["situacao"] == "resolvido"
    repetido = cliente.post(f"{rota}/decisao", json={"aprovado": True}, headers=token)
    assert repetido.status_code == 409


def test_erros_claros(cliente):
    assert cliente.get("/chamados/nada").status_code == 404
    assert cliente.post("/chamados", json={**ERP, "solicitante": "zeca"}).status_code == 422
    assert cliente.post("/chamados", json={**ERP, "texto": ""}).status_code == 422
