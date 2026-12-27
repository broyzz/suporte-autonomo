"""Oculta dados pessoais e senhas antes de o texto chegar ao modelo ou ao banco."""

import re

PADROES = [
    (re.compile(r"\b\d{3}\.?\d{3}\.?\d{3}-?\d{2}\b"), "[cpf]"),
    (re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b"), "[email]"),
    (re.compile(r"(?i)\b(senha)(\s+(?:é|e|atual é)\s+|\s*[:=]\s*)\S+"), r"\1\2[senha]"),
]


def ocultar(texto: str) -> str:
    for padrao, troca in PADROES:
        texto = padrao.sub(troca, texto)
    return texto
