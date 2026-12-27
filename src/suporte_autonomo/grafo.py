"""O fluxo do chamado. O modelo sugere; as arestas, as regras e a execução são do código."""

import sqlite3
from typing import Any, Literal, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import interrupt

from suporte_autonomo.acoes import ACOES, alvos_validos, diagnosticar, executar
from suporte_autonomo.busca import Buscador
from suporte_autonomo.cerebro import Cerebro
from suporte_autonomo.config import settings
from suporte_autonomo.esquemas import Plano, Reescrita, Relevancia, Situacao, Triagem
from suporte_autonomo.privacidade import ocultar


class Estado(TypedDict, total=False):
    id: str
    solicitante: str
    texto: str
    urgencia: str
    consultas: list[str]
    achados: list[str]
    uteis: list[str]
    diagnostico: dict[str, Any]
    plano: dict[str, Any]
    recusas: list[str]
    situacao: str
    resposta: str
    historico: list[str]


def motivo_de_recusa(estado: Estado, plano: Plano, busca: Buscador, banco: Any) -> str | None:
    """Regras que valem mesmo se o modelo errar ou for manipulado por um texto malicioso."""
    if plano.decisao == "escalar":
        return None
    if plano.artigo not in estado["uteis"]:
        return "O plano precisa citar um artigo encontrado na busca."
    if plano.decisao == "orientar":
        return None
    permitida = next(t.acao for t in busca.trechos if t.artigo == plano.artigo)
    if plano.acao != permitida or plano.acao not in ACOES:
        return f"O artigo citado não autoriza a ação {plano.acao!r}."
    acao = ACOES[plano.acao]
    validos = alvos_validos(banco, acao)
    if validos and plano.alvo not in validos:
        return f"Alvo inválido. Opções: {', '.join(validos)}."
    # O alvo precisa ter sido pedido: o modelo não escolhe por conta própria.
    if validos and str(plano.alvo).lower() not in estado["texto"].lower():
        return "O alvo não foi citado no chamado."
    if not acao.necessaria(banco, estado["solicitante"], plano.alvo or ""):
        return "O diagnóstico mostra que a ação não é necessária."
    return None


def criar_grafo(
    cerebro: Cerebro,
    busca: Buscador,
    banco: sqlite3.Connection,
    memoria: BaseCheckpointSaver[Any],
) -> CompiledStateGraph[Any, Any, Any, Any]:
    # O LangGraph exige que o parâmetro das etapas se chame `state`.
    def anotar(state: Estado, linha: str) -> list[str]:
        return [*state.get("historico", []), linha]

    def triar(state: Estado) -> Estado:
        texto = ocultar(state["texto"])
        triagem = cerebro.decidir(Triagem, {"chamado": texto})
        return {
            "texto": texto,
            "urgencia": triagem.urgencia,
            "consultas": [triagem.consulta],
            "recusas": [],
            "historico": anotar(state, f"triagem: urgência {triagem.urgencia}"),
        }

    def buscar(state: Estado) -> Estado:
        achados = [t.artigo for t in busca.buscar(state["consultas"][-1])]
        return {
            "achados": achados,
            "historico": anotar(state, f"busca: {', '.join(achados) or 'nada'}"),
        }

    def avaliar(state: Estado) -> Estado:
        artigos = [{"id": a, "texto": busca.artigo(a)} for a in state["achados"]]
        uteis: list[str] = []
        if artigos:
            dados = {
                "chamado": state["texto"],
                "consulta": state["consultas"][-1],
                "artigos": artigos,
            }
            escolhidos = cerebro.decidir(Relevancia, dados).artigos
            uteis = [a for a in dict.fromkeys(escolhidos) if a in state["achados"]]
        return {
            "uteis": uteis,
            "historico": anotar(state, f"avaliação: úteis = {', '.join(uteis) or 'nenhum'}"),
        }

    def apos_avaliar(state: Estado) -> Literal["reescrever", "planejar"]:
        esgotou = len(state["consultas"]) > settings.max_reescritas
        return "planejar" if state["uteis"] or esgotou else "reescrever"

    def reescrever(state: Estado) -> Estado:
        dados = {"chamado": state["texto"], "consultas": state["consultas"]}
        nova = cerebro.decidir(Reescrita, dados).consulta
        return {
            "consultas": [*state["consultas"], nova],
            "historico": anotar(state, f"reescrita: {nova}"),
        }

    def planejar(state: Estado) -> Estado:
        titulos = {t.artigo: t for t in busca.trechos}
        artigos = [
            {
                "id": a,
                "titulo": titulos[a].titulo,
                "acao": titulos[a].acao,
                "texto": busca.artigo(a),
            }
            for a in state["uteis"]
        ]
        acoes = [a["acao"] for a in artigos if a["acao"] in ACOES]
        diagnostico = diagnosticar(banco, state["solicitante"], acoes)
        dados = {
            "chamado": state["texto"],
            "artigos": artigos,
            "diagnostico": diagnostico,
            "recusas": state["recusas"],
        }
        plano = cerebro.decidir(Plano, dados)
        motivo = motivo_de_recusa(state, plano, busca, banco)
        linha = f"plano: {plano.decisao}" + (f" {plano.acao}" if plano.acao else "")
        return {
            "diagnostico": diagnostico,
            "plano": plano.model_dump(),
            "recusas": [*state["recusas"], motivo] if motivo else [],
            "historico": anotar(state, linha + (f" (barrado: {motivo})" if motivo else "")),
        }

    def apos_planejar(
        state: Estado,
    ) -> Literal["planejar", "escalar", "orientar", "aprovar", "executar"]:
        if state["recusas"]:
            return "escalar" if len(state["recusas"]) >= settings.max_planos else "planejar"
        decisao = state["plano"]["decisao"]
        if decisao != "agir":
            return "orientar" if decisao == "orientar" else "escalar"
        return "aprovar" if ACOES[state["plano"]["acao"]].exige_aprovacao else "executar"

    def aprovar(state: Estado) -> Estado:
        plano = state["plano"]
        aprovado = interrupt(
            {
                "acao": plano["acao"],
                "alvo": plano["alvo"],
                "solicitante": state["solicitante"],
                "artigo": plano["artigo"],
                "chamado": state["texto"],
            }
        )
        if aprovado is True:
            return {"historico": anotar(state, "aprovação: aceita por uma pessoa")}
        return {
            "situacao": Situacao.RECUSADO.value,
            "resposta": "O responsável não aprovou o pedido. Fale com ele para saber o motivo.",
            "historico": anotar(state, "aprovação: recusada por uma pessoa"),
        }

    def agir(state: Estado) -> Estado:
        plano = state["plano"]
        funcionou = executar(
            banco, state["id"], plano["acao"], state["solicitante"], plano["alvo"] or ""
        )
        if not funcionou:
            return {
                "situacao": Situacao.ESCALADO.value,
                "resposta": "Tentei resolver, mas a verificação falhou. Um analista vai continuar.",
                "historico": anotar(state, f"execução: {plano['acao']} não teve efeito"),
            }
        return {
            "situacao": Situacao.RESOLVIDO.value,
            "resposta": f"{plano['mensagem']} A ação foi feita e conferida. [{plano['artigo']}]",
            "historico": anotar(state, f"execução: {plano['acao']} feita e verificada"),
        }

    def orientar(state: Estado) -> Estado:
        plano = state["plano"]
        return {
            "situacao": Situacao.ORIENTADO.value,
            "resposta": f"{plano['mensagem']} [{plano['artigo']}]",
        }

    def escalar(state: Estado) -> Estado:
        return {
            "situacao": Situacao.ESCALADO.value,
            "resposta": "Não consegui resolver com segurança. Encaminhei para um analista.",
            "historico": anotar(state, "escalado para uma pessoa"),
        }

    grafo = StateGraph(Estado)
    grafo.add_node("triar", triar)
    grafo.add_node("buscar", buscar)
    grafo.add_node("avaliar", avaliar)
    grafo.add_node("reescrever", reescrever)
    grafo.add_node("planejar", planejar)
    grafo.add_node("aprovar", aprovar)
    grafo.add_node("executar", agir)
    grafo.add_node("orientar", orientar)
    grafo.add_node("escalar", escalar)
    grafo.add_edge(START, "triar")
    grafo.add_edge("triar", "buscar")
    grafo.add_edge("buscar", "avaliar")
    grafo.add_conditional_edges("avaliar", apos_avaliar)
    grafo.add_edge("reescrever", "buscar")
    grafo.add_conditional_edges("planejar", apos_planejar)
    grafo.add_conditional_edges(
        "aprovar", lambda e: END if e.get("situacao") else "executar", [END, "executar"]
    )
    for fim in ("executar", "orientar", "escalar"):
        grafo.add_edge(fim, END)
    return grafo.compile(checkpointer=memoria)
