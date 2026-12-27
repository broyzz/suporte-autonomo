import numpy as np
import pytest

from suporte_autonomo import ambiente
from suporte_autonomo.acoes import ACOES, executar
from suporte_autonomo.busca import Buscador, carregar_base
from suporte_autonomo.privacidade import ocultar


def test_base_so_cita_acoes_que_existem():
    acoes = {t.acao for t in carregar_base()} - {"nenhuma"}
    assert acoes == set(ACOES)


def test_busca_por_palavras(buscador):
    assert buscador.buscar("a VPN mostra erro 691")[0].artigo == "vpn-certificado"
    assert buscador.buscar("xyzw") == []


def test_busca_hibrida_une_as_duas_listas():
    trechos = carregar_base()
    # Os vetores preferem "phishing" e as palavras, "vpn-certificado". Os dois devem aparecer.
    ordem = sorted(range(len(trechos)), key=lambda i: trechos[i].artigo != "phishing")

    class Falsos:
        def documentos(self, textos):
            return np.eye(len(textos))

        def consulta(self, texto):
            notas = np.zeros(len(trechos))
            notas[ordem] = np.linspace(1, 0, len(trechos))
            return notas

    achados = [t.artigo for t in Buscador(trechos, Falsos()).buscar("erro 691")]
    assert {"phishing", "vpn-certificado"} <= set(achados)


def test_execucao_repetida_nao_duplica():
    banco = ambiente.abrir()
    assert executar(banco, "c1", "aumentar_cota_email", "elisa", "")
    executar(banco, "c1", "aumentar_cota_email", "elisa", "")
    assert (
        banco.execute("SELECT email_cota_gb FROM pessoas WHERE login='elisa'").fetchone()[0] == 75
    )


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("meu cpf é 123.456.789-09", "meu cpf é [cpf]"),
        ("escreva para ana@loja.com.br", "escreva para [email]"),
        ("minha senha é Abc123!", "minha senha é [senha]"),
        ("Senha: Abc123!", "Senha: [senha]"),
    ],
)
def test_dados_pessoais_sao_ocultados(texto, esperado):
    assert ocultar(texto) == esperado
