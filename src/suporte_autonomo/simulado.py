"""Modelo de mentira, com regras por palavras. Exercita o sistema inteiro sem chave e sem custo.

Ele passa pelo mesmo caminho de um modelo real (mensagens, ferramenta de saída e validação).
Não mede a qualidade de uma IA.
"""

import json
from typing import Any

from pydantic import BaseModel
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from suporte_autonomo.busca import palavras
from suporte_autonomo.esquemas import Plano, Reescrita, Relevancia, Triagem

# Linguagem do dia a dia -> termos da base. É o que um modelo real faria com conhecimento geral.
SINONIMOS = {
    "home": "vpn certificado rede da empresa trabalhando de casa",
    "office": "vpn certificado rede da empresa trabalhando de casa",
    "autent": "código de verificação duas etapas celular autenticador",
    "token": "código de verificação duas etapas celular autenticador",
    "lerdo": "computador lento espaço em disco",
    "lerda": "computador lento espaço em disco",
    "trava": "conta bloqueada tentativas senha login",
    "folha": "documentos fila impressão impressora",
    "tela": "segundo monitor sem sinal notebook",
    "golpe": "mensagem estranha link phishing",
    "boleto": "mensagem estranha link anexo pagamento phishing",
}


def _triar(d: dict[str, Any]) -> dict[str, Any]:
    urgente = {"urgent", "parado", "parada", "ningue", "todos"} & set(palavras(d["chamado"]))
    return {"urgencia": "alta" if urgente else "media", "consulta": d["chamado"][:300]}


def _relevancia(d: dict[str, Any]) -> dict[str, Any]:
    procurado = set(palavras(d["consulta"]))
    notas = {a["id"]: len(procurado & set(palavras(a["texto"]))) for a in d["artigos"]}
    return {"artigos": sorted((a for a in notas if notas[a] >= 3), key=lambda a: -notas[a])}


def _reescrever(d: dict[str, Any]) -> dict[str, Any]:
    termos = dict.fromkeys(SINONIMOS[p] for p in palavras(d["chamado"]) if p in SINONIMOS)
    return {"consulta": " ".join(termos)[:300] or d["chamado"][:300]}


def _planejar(d: dict[str, Any]) -> dict[str, Any]:
    if not d["artigos"] or d["recusas"]:
        return {"decisao": "escalar", "mensagem": "Encaminhei seu chamado para um analista."}
    artigo = d["artigos"][0]
    orientar = {"decisao": "orientar", "artigo": artigo["id"], "mensagem": artigo["texto"][-800:]}
    if artigo["acao"] == "nenhuma":
        return orientar
    estado = d["diagnostico"][artigo["acao"]]
    alvo = None
    if "necessaria_por_alvo" in estado:
        citado = d["chamado"].lower()
        alvo = next((a for a in estado["necessaria_por_alvo"] if a in citado), None)
        if alvo is None:
            return {
                "decisao": "escalar",
                "mensagem": "Não identifiquei o item do pedido. Encaminhei para um analista.",
            }
        necessaria = estado["necessaria_por_alvo"][alvo]
    else:
        necessaria = estado["necessaria"]
    if not necessaria:
        return orientar
    return {
        "decisao": "agir",
        "artigo": artigo["id"],
        "acao": artigo["acao"],
        "alvo": alvo,
        "mensagem": f'Vou tratar conforme o artigo "{artigo["titulo"]}".',
    }


REGRAS = {Triagem: _triar, Relevancia: _relevancia, Reescrita: _reescrever, Plano: _planejar}


def criar_simulado(saida: type[BaseModel]) -> FunctionModel:
    def responder(mensagens: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        pedido = next(p for p in mensagens[0].parts if isinstance(p, UserPromptPart))
        resposta = REGRAS[saida](json.loads(str(pedido.content)))  # type: ignore[index]
        return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, resposta)])

    return FunctionModel(responder, model_name="simulado")
