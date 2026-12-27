"""Empresa fictícia em SQLite: contas, serviços e licenças que as ações alteram."""

import sqlite3
from pathlib import Path

ESQUEMA = """
CREATE TABLE IF NOT EXISTS pessoas (
    login TEXT PRIMARY KEY, bloqueada INTEGER, mfa_perdido INTEGER,
    vpn_vencida INTEGER, disco_pct INTEGER, email_gb REAL, email_cota_gb REAL
);
CREATE TABLE IF NOT EXISTS servicos (nome TEXT PRIMARY KEY, no_ar INTEGER);
CREATE TABLE IF NOT EXISTS impressoras (nome TEXT PRIMARY KEY, na_fila INTEGER);
CREATE TABLE IF NOT EXISTS licencas (software TEXT PRIMARY KEY, livres INTEGER);
CREATE TABLE IF NOT EXISTS pastas (nome TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS acessos (login TEXT, tipo TEXT, alvo TEXT, UNIQUE (login, tipo, alvo));
CREATE TABLE IF NOT EXISTS execucoes (
    chamado TEXT PRIMARY KEY, acao TEXT, login TEXT, alvo TEXT,
    quando TEXT DEFAULT CURRENT_TIMESTAMP
);
"""

PESSOAS = [
    ("ana", 1, 0, 0, 55, 10, 50),
    ("bruno", 0, 1, 0, 60, 12, 50),
    ("carla", 0, 0, 1, 40, 20, 50),
    ("diego", 0, 0, 0, 97, 8, 50),
    ("elisa", 0, 0, 0, 50, 50, 50),
    ("fabio", 0, 0, 0, 45, 15, 50),
]


def abrir(caminho: Path | str = ":memory:") -> sqlite3.Connection:
    """Abre o ambiente e o preenche na primeira vez."""
    banco = sqlite3.connect(caminho, check_same_thread=False, isolation_level=None)
    banco.row_factory = sqlite3.Row
    banco.executescript(ESQUEMA)
    if not banco.execute("SELECT 1 FROM pessoas").fetchone():
        banco.executemany("INSERT INTO pessoas VALUES (?,?,?,?,?,?,?)", PESSOAS)
        banco.executemany(
            "INSERT INTO servicos VALUES (?,?)", [("erp", 0), ("crm", 1), ("intranet", 1)]
        )
        banco.executemany(
            "INSERT INTO impressoras VALUES (?,?)", [("fiscal-2", 14), ("recepcao", 0)]
        )
        banco.executemany(
            "INSERT INTO licencas VALUES (?,?)", [("figma", 3), ("power bi", 1), ("autocad", 0)]
        )
        banco.executemany("INSERT INTO pastas VALUES (?)", [("financeiro",), ("marketing",)])
    return banco


def pessoa_existe(banco: sqlite3.Connection, login: str) -> bool:
    return banco.execute("SELECT 1 FROM pessoas WHERE login=?", (login,)).fetchone() is not None
