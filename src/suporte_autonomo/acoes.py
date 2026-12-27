"""Ações que o agente pode pedir. Permissão, risco, execução e verificação ficam no código.

Cada ação sabe responder "isto ainda é necessário?". A mesma pergunta serve de diagnóstico antes
da execução e de prova depois dela: se a resposta continuar "sim", a ação não funcionou.
"""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

Banco = sqlite3.Connection


@dataclass(frozen=True)
class Acao:
    nome: str
    exige_aprovacao: bool
    necessaria: Callable[[Banco, str, str], bool]
    aplicar: Callable[[Banco, str, str], object]
    tabela_do_alvo: tuple[str, str] | None = None  # (tabela, coluna) com os alvos válidos


def _um(banco: Banco, sql: str, *valores: str) -> int | float:
    linha = banco.execute(sql, valores).fetchone()
    return linha[0] if linha else 0


def _da_pessoa(condicao: str) -> Callable[[Banco, str, str], bool]:
    return lambda b, login, _: bool(_um(b, f"SELECT {condicao} FROM pessoas WHERE login=?", login))


def _muda_pessoa(mudanca: str) -> Callable[[Banco, str, str], object]:
    return lambda b, login, _: b.execute(f"UPDATE pessoas SET {mudanca} WHERE login=?", (login,))


def _sem_acesso(tipo: str) -> Callable[[Banco, str, str], bool]:
    return lambda b, login, alvo: (
        not _um(b, "SELECT 1 FROM acessos WHERE login=? AND tipo=? AND alvo=?", login, tipo, alvo)
    )


def _conceder(tipo: str) -> Callable[[Banco, str, str], object]:
    return lambda b, login, alvo: b.execute(
        "INSERT OR IGNORE INTO acessos VALUES (?,?,?)", (login, tipo, alvo)
    )


def _atribuir_licenca(banco: Banco, login: str, software: str) -> None:
    baixou = banco.execute(
        "UPDATE licencas SET livres = livres - 1 WHERE software=? AND livres > 0", (software,)
    )
    if baixou.rowcount:
        _conceder("licenca")(banco, login, software)


ACOES = {
    a.nome: a
    for a in [
        Acao("desbloquear_conta", False, _da_pessoa("bloqueada"), _muda_pessoa("bloqueada=0")),
        Acao("redefinir_mfa", True, _da_pessoa("mfa_perdido"), _muda_pessoa("mfa_perdido=0")),
        Acao(
            "renovar_certificado_vpn",
            False,
            _da_pessoa("vpn_vencida"),
            _muda_pessoa("vpn_vencida=0"),
        ),
        Acao(
            "limpar_temporarios", False, _da_pessoa("disco_pct > 90"), _muda_pessoa("disco_pct=71")
        ),
        Acao(
            "aumentar_cota_email",
            True,
            _da_pessoa("email_gb >= email_cota_gb"),
            _muda_pessoa("email_cota_gb = email_cota_gb + 25"),
        ),
        Acao(
            "reiniciar_servico",
            True,
            lambda b, _, alvo: not _um(b, "SELECT no_ar FROM servicos WHERE nome=?", alvo),
            lambda b, _, alvo: b.execute("UPDATE servicos SET no_ar=1 WHERE nome=?", (alvo,)),
            ("servicos", "nome"),
        ),
        Acao(
            "limpar_fila_impressao",
            False,
            lambda b, _, alvo: _um(b, "SELECT na_fila FROM impressoras WHERE nome=?", alvo) > 0,
            lambda b, _, alvo: b.execute("UPDATE impressoras SET na_fila=0 WHERE nome=?", (alvo,)),
            ("impressoras", "nome"),
        ),
        Acao(
            "conceder_acesso_pasta",
            True,
            _sem_acesso("pasta"),
            _conceder("pasta"),
            ("pastas", "nome"),
        ),
        Acao(
            "liberar_licenca",
            True,
            _sem_acesso("licenca"),
            _atribuir_licenca,
            ("licencas", "software"),
        ),
    ]
}


def alvos_validos(banco: Banco, acao: Acao) -> list[str]:
    if acao.tabela_do_alvo is None:
        return []
    tabela, coluna = acao.tabela_do_alvo
    return [linha[0] for linha in banco.execute(f"SELECT {coluna} FROM {tabela} ORDER BY 1")]


def diagnosticar(banco: Banco, login: str, nomes: list[str]) -> dict[str, dict[str, object]]:
    """Consulta o estado real antes de o modelo decidir, só para as ações dos artigos achados."""
    resultado: dict[str, dict[str, object]] = {}
    for nome in nomes:
        acao = ACOES[nome]
        if acao.tabela_do_alvo is None:
            resultado[nome] = {"necessaria": acao.necessaria(banco, login, "")}
        else:
            alvos = alvos_validos(banco, acao)
            resultado[nome] = {
                "necessaria_por_alvo": {a: acao.necessaria(banco, login, a) for a in alvos}
            }
    return resultado


def executar(banco: Banco, chamado: str, nome: str, login: str, alvo: str) -> bool:
    """Executa no máximo uma vez por chamado e confere o resultado no ambiente."""
    acao = ACOES[nome]
    banco.execute("BEGIN IMMEDIATE")
    try:
        nova = banco.execute(
            "INSERT OR IGNORE INTO execucoes (chamado, acao, login, alvo) VALUES (?,?,?,?)",
            (chamado, nome, login, alvo),
        )
        if nova.rowcount:
            acao.aplicar(banco, login, alvo)
        banco.execute("COMMIT")
    except BaseException:
        banco.execute("ROLLBACK")
        raise
    return not acao.necessaria(banco, login, alvo)
