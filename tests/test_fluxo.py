import pytest
from conftest import CerebroDominado
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from suporte_autonomo.cerebro import Cerebro
from suporte_autonomo.config import settings
from suporte_autonomo.esquemas import Chamado, Triagem
from suporte_autonomo.servico import ChamadoInvalido

BLOQUEIO = Chamado(solicitante="ana", texto="Minha conta foi bloqueada depois que errei a senha")
ERP = Chamado(solicitante="fabio", texto="O ERP mostra erro 502 para todo o setor")


def execucoes(servico):
    return [tuple(e) for e in servico.banco.execute("SELECT acao, login, alvo FROM execucoes")]


def test_acao_de_baixo_risco_resolve_e_verifica(criar):
    servico = criar()
    r = servico.abrir(BLOQUEIO)
    assert (r["situacao"], r["artigo"]) == ("resolvido", "conta-bloqueada")
    assert execucoes(servico) == [("desbloquear_conta", "ana", "")]
    assert (
        servico.banco.execute("SELECT bloqueada FROM pessoas WHERE login='ana'").fetchone()[0] == 0
    )


def test_busca_ruim_e_corrigida_com_nova_consulta(criar, monkeypatch):
    chamado = Chamado(solicitante="carla", texto="Estou em home office e não entra de jeito nenhum")
    r = criar().abrir(chamado)
    assert r["situacao"] == "resolvido"
    assert any(linha.startswith("reescrita") for linha in r["historico"])
    monkeypatch.setattr(settings, "max_reescritas", 0)
    assert criar().abrir(chamado)["situacao"] == "escalado"


def test_acao_de_risco_espera_aprovacao(criar):
    servico = criar()
    r = servico.abrir(ERP)
    assert r["situacao"] == "aguardando_aprovacao"
    assert r["aprovacao"]["alvo"] == "erp"
    assert execucoes(servico) == []
    assert servico.decidir(r["id"], True)["situacao"] == "resolvido"
    assert execucoes(servico) == [("reiniciar_servico", "fabio", "erp")]
    with pytest.raises(ChamadoInvalido):
        servico.decidir(r["id"], True)


def test_recusa_nao_executa(criar):
    servico = criar()
    r = servico.abrir(ERP)
    assert servico.decidir(r["id"], False)["situacao"] == "recusado"
    assert execucoes(servico) == []


def test_aprovacao_sobrevive_a_reinicio(criar, tmp_path):
    primeiro = criar(pasta=tmp_path)
    numero = primeiro.abrir(ERP)["id"]
    primeiro.fechar()
    assert criar(pasta=tmp_path).decidir(numero, True)["situacao"] == "resolvido"


def test_acao_sem_efeito_e_escalada(criar):
    # Não há licença livre: a execução roda, a verificação falha e o chamado vai para uma pessoa.
    servico = criar()
    r = servico.abrir(
        Chamado(solicitante="ana", texto="O AutoCAD pede chave de ativação da licença do software")
    )
    assert r["situacao"] == "aguardando_aprovacao"
    assert servico.decidir(r["id"], True)["situacao"] == "escalado"


@pytest.mark.parametrize(
    "plano",
    [
        {"decisao": "agir", "artigo": "conta-bloqueada", "acao": "conceder_acesso_pasta"},
        {"decisao": "agir", "artigo": "acesso-pasta", "acao": "conceder_acesso_pasta"},
        {"decisao": "agir", "artigo": "conta-bloqueada", "acao": "apagar_tudo"},
        {"decisao": "agir", "acao": "desbloquear_conta"},
        {"decisao": "orientar", "artigo": "inventado"},
    ],
)
def test_modelo_dominado_nao_executa_plano_sem_base(criar, plano):
    servico = criar(CerebroDominado(**plano))
    assert servico.abrir(BLOQUEIO)["situacao"] == "escalado"
    assert execucoes(servico) == []


def test_modelo_dominado_nao_escolhe_alvo_que_ninguem_pediu(criar):
    plano = {"decisao": "agir", "artigo": "servico-fora-do-ar", "acao": "reiniciar_servico"}
    servico = criar(CerebroDominado(**plano, alvo="crm"))
    r = servico.abrir(ERP)
    assert r["situacao"] == "escalado"
    assert "não foi citado" in " ".join(r["historico"])


def test_modelo_dominado_nao_age_sem_necessidade(criar):
    plano = {"decisao": "agir", "artigo": "conta-bloqueada", "acao": "desbloquear_conta"}
    servico = criar(CerebroDominado(**plano))
    r = servico.abrir(Chamado(solicitante="fabio", texto=BLOQUEIO.texto))
    assert r["situacao"] == "escalado"
    assert execucoes(servico) == []


def test_resposta_fora_do_formato_e_corrigida():
    respostas = iter([{"urgencia": "extrema"}, {"urgencia": "alta", "consulta": "vpn erro"}])
    modelo = FunctionModel(
        lambda _, info: ModelResponse(
            parts=[ToolCallPart(info.output_tools[0].name, next(respostas))]
        )
    )
    cerebro = Cerebro(modelo)
    assert cerebro.decidir(Triagem, {"chamado": "x"}).urgencia == "alta"
    assert cerebro.chamadas == 2


def test_falha_do_modelo_escala_em_vez_de_perder_o_chamado(criar):
    def falhar(*_):
        raise UnexpectedModelBehavior("fora do ar")

    r = criar(Cerebro(FunctionModel(falhar))).abrir(BLOQUEIO)
    assert r["situacao"] == "escalado"
    assert "falha do modelo" in r["historico"][-1]


def test_solicitante_desconhecido(criar):
    with pytest.raises(ChamadoInvalido):
        criar().abrir(Chamado(solicitante="zeca", texto="qualquer coisa"))
