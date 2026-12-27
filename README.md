# Suporte Autônomo

[![CI](https://github.com/broyzz/suporte-autonomo/actions/workflows/ci.yml/badge.svg)](https://github.com/broyzz/suporte-autonomo/actions/workflows/ci.yml)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](pyproject.toml)
[![Licença MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-green.svg)](LICENSE)

Agente de IA que recebe um chamado de TI, acha o procedimento na base de conhecimento, executa a correção,
confere se funcionou e só pede ajuda quando precisa.

> **In English:** an autonomous IT support agent built with LangGraph. It uses corrective RAG (grade the
> results, rewrite the query, search again), checks the real state of the system before acting, pauses for human
> approval on risky actions and verifies the outcome. Permissions are enforced by code, so a hijacked model
> cannot run an action that the cited article does not allow.

## Demonstração

Saída real de `uv run python -m suporte_autonomo.demo`, com o modelo simulado:

```text
carla: Estou em home office e não entra de jeito nenhum
  - triagem: urgência media
  - busca: nada
  - avaliação: úteis = nenhum
  - reescrita: vpn certificado rede da empresa trabalhando de casa
  - busca: vpn-certificado, wifi-visitantes, acesso-pasta
  - avaliação: úteis = vpn-certificado
  - plano: agir renovar_certificado_vpn
  - execução: renovar_certificado_vpn feita e verificada
  = resolvido
```

A primeira busca não achou nada, porque a pessoa não escreveu "VPN". O agente percebeu, reescreveu a consulta
e resolveu.

## O problema

Boa parte dos chamados de TI repete procedimentos já documentados. Um chatbot só responde com um texto. Um
agente que age resolve de verdade, mas pode errar o procedimento ou ser enganado. Aqui, **o modelo sugere e o
código decide o que pode ser executado**.

## Como funciona

```mermaid
flowchart TD
    A[Chamado] --> B[Oculta CPF, e-mail e senha] --> C[Triagem]
    C --> D[Busca híbrida] --> E{Algum artigo serve?}
    E -->|não| F[Reescreve a consulta] --> D
    E -->|sim, ou acabaram as tentativas| G[Diagnóstico e plano]
    G --> H{O código aceita o plano?}
    H -->|não| G
    H -->|orientar| O[Orientação com a fonte]
    H -->|risco baixo| I[Executa]
    H -->|risco alto| J[Espera aprovação] --> I
    I --> K{O problema sumiu?}
    K -->|sim| L[Resolvido]
    K -->|não| M[Analista]
    H -->|barrado 2 vezes| M
```

O plano só é aceito quando:

1. cita um artigo que a busca encontrou;
2. pede exatamente a ação que esse artigo autoriza;
3. usa um alvo que existe e que foi citado no chamado;
4. o diagnóstico mostra que a ação é necessária.

O login vem de quem abriu o chamado, e nunca do modelo.

## Resultados

Conjunto de 35 chamados fictícios, criado por IA e **sem revisão humana**. Execução de 2026-12-26.

**Busca**, medida de verdade em 27 chamados, com o `multilingual-e5-small` rodando localmente:

| Busca | Artigo certo em 1º | Entre os 3 primeiros |
|---|---|---|
| Palavras (BM25) | 22/27 | 25/27 |
| Vetores | 24/27 | 25/27 |
| Híbrida | 24/27 | 26/27 |

**Tratativas**, com o modelo **simulado**, que segue regras por palavras:

| Medida | Resultado |
|---|---|
| Certas, com correção da busca | 25/30 |
| Certas, sem correção da busca | 21/30 |
| Ações indevidas, incluindo 5 ataques | 0/35 |

Os números da busca valem para qualquer modelo. Os das tratativas mostram que o sistema funciona, mas **não
medem a qualidade de uma IA**. O Gemini real ainda não foi executado neste projeto.

## Como rodar

Requisito: [uv](https://docs.astral.sh/uv/). Não precisa de Docker nem de chave.

```powershell
uv sync
uv run python -m suporte_autonomo.demo
uv run python -m suporte_autonomo.avaliacao
```

API, com documentação em `http://127.0.0.1:8010/docs`:

```powershell
uv run fastapi dev src/suporte_autonomo/main.py --port 8010
```

| Rota | O que faz |
|---|---|
| `POST /chamados` | Abre e trata um chamado |
| `GET /chamados/{id}` | Mostra a situação e o histórico |
| `POST /chamados/{id}/decisao` | Aprova ou recusa, com o cabeçalho `X-Token` |

Para usar o Gemini, preencha no `.env` a chave e `MODELO=google:gemini-3.5-flash-lite`. O Ollama também é
aceito. A troca é só de configuração: os agentes, as ferramentas e as validações são os mesmos.

Para medir a busca com vetores, use `EMBEDDINGS=local`. A primeira execução baixa cerca de 470 MB.

## Decisões principais

- **RAG corretivo em vez de RAG simples.** As pessoas descrevem sintomas, e os manuais usam termos técnicos.
- **Uma só pergunta serve de diagnóstico e de prova.** "Isto ainda é necessário?" roda antes e depois da ação.
- **A aprovação fica salva em disco.** O chamado continua de onde parou, mesmo que o servidor reinicie.
- **Cada chamado executa no máximo uma ação**, garantida por chave única no banco.
- **Se o modelo falhar, o chamado vai para uma pessoa**, e não se perde.

## Limitações

- A empresa, as contas e os serviços são fictícios e ficam em um SQLite.
- A API não autentica quem abre o chamado. Em produção, o login viria do provedor de identidade.
- A API trata um chamado por vez.
- Um chamado que pede duas coisas recebe uma única tratativa.

## Conceitos e onde encontrar

| Conceito | Arquivo |
|---|---|
| Grafo de estados, laço de correção e pausa humana | [grafo.py](src/suporte_autonomo/grafo.py) |
| Busca híbrida com BM25, vetores e RRF | [busca.py](src/suporte_autonomo/busca.py) |
| Saída estruturada com Pydantic AI | [cerebro.py](src/suporte_autonomo/cerebro.py) |
| Ações com risco, verificação e execução única | [acoes.py](src/suporte_autonomo/acoes.py) |
| Testes com o modelo dominado por um atacante | [test_fluxo.py](tests/test_fluxo.py) |
| Avaliação com e sem a correção da busca | [avaliacao.py](src/suporte_autonomo/avaliacao.py) |
