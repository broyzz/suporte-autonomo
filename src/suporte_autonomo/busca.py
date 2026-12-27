"""Busca híbrida na base de conhecimento: palavras (BM25) e sentido (vetores), unidas por RRF."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from importlib import resources
from typing import Literal, Protocol

import numpy as np

Modo = Literal["palavras", "vetores", "hibrida"]
TEXTO_VAZIAS = """
a o e de da do das dos em no na nos nas um uma que se por para com sem ao aos as os eu meu
minha meus minhas ele ela isso isto esta este estou foi ser tem ter mais mas ou ja nao sim
como quando depois pelo pela pode preciso quero aqui la muito tudo nada so me voces voce
"""
VAZIAS = set(TEXTO_VAZIAS.split())


@dataclass(frozen=True)
class Trecho:
    artigo: str
    titulo: str
    acao: str
    texto: str


class Embeddings(Protocol):
    def documentos(self, textos: list[str]) -> np.ndarray: ...

    def consulta(self, texto: str) -> np.ndarray: ...


def palavras(texto: str) -> list[str]:
    """Minúsculas, sem acento, sem palavras vazias e cortadas em 6 letras (radical aproximado)."""
    plano = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return [p[:6] for p in re.findall(r"[a-z0-9]+", plano) if p not in VAZIAS and len(p) > 1]


def carregar_base() -> list[Trecho]:
    """Divide cada artigo por seção. O título vai junto, para o trecho fazer sentido sozinho."""
    trechos = []
    pasta = resources.files("suporte_autonomo") / "conhecimento"
    for arquivo in sorted(pasta.iterdir(), key=lambda a: a.name):
        _, cabecalho, corpo = arquivo.read_text(encoding="utf-8").split("---", 2)
        dados = dict(linha.split(": ", 1) for linha in cabecalho.strip().splitlines())
        for secao in re.split(r"^## ", corpo, flags=re.M)[1:]:
            trechos.append(
                Trecho(
                    arquivo.name.removesuffix(".md"),
                    dados["titulo"],
                    dados["acao"],
                    f"{dados['titulo']}. {' '.join(secao.split())}",
                )
            )
    return trechos


class Buscador:
    def __init__(self, trechos: list[Trecho], embeddings: Embeddings | None = None) -> None:
        self.trechos = trechos
        self.embeddings = embeddings
        self.termos = [Counter(palavras(t.texto)) for t in trechos]
        self.media = sum(c.total() for c in self.termos) / len(trechos)
        self.presenca = Counter(p for c in self.termos for p in c)
        self.vetores = embeddings.documentos([t.texto for t in trechos]) if embeddings else None

    def buscar(self, consulta: str, limite: int = 3, modo: Modo = "hibrida") -> list[Trecho]:
        """Devolve o melhor trecho de cada artigo, até o limite de artigos."""
        listas = []
        if modo != "vetores" or self.vetores is None:
            listas.append(self._por_palavras(consulta))
        if modo != "palavras" and self.vetores is not None:
            listas.append(self._por_vetores(consulta))
        pontos: Counter[int] = Counter()
        for lista in listas:
            for posicao, indice in enumerate(lista):
                pontos[indice] += 1 / (60 + posicao)  # type: ignore[assignment]
        achados: dict[str, Trecho] = {}
        for indice, _ in pontos.most_common():
            achados.setdefault(self.trechos[indice].artigo, self.trechos[indice])
        return list(achados.values())[:limite]

    def artigo(self, nome: str) -> str:
        return "\n".join(t.texto for t in self.trechos if t.artigo == nome)

    def _por_palavras(self, consulta: str) -> list[int]:
        notas = []
        for termos in self.termos:
            nota = 0.0
            for p in set(palavras(consulta)) & termos.keys():
                n = self.presenca[p]
                raridade = math.log(1 + (len(self.termos) - n + 0.5) / (n + 0.5))
                tamanho = 1.5 * (0.25 + 0.75 * termos.total() / self.media)
                nota += raridade * termos[p] * 2.5 / (termos[p] + tamanho)
            notas.append(nota)
        ordem = sorted(range(len(notas)), key=lambda i: -notas[i])
        return [i for i in ordem if notas[i] > 0]

    def _por_vetores(self, consulta: str) -> list[int]:
        assert self.embeddings is not None and self.vetores is not None
        semelhanca = self.vetores @ self.embeddings.consulta(consulta)
        return [int(i) for i in np.argsort(-semelhanca)]


class EmbeddingsLocal:
    """multilingual-e5-small, executado no processador. Nada sai do computador."""

    MODELO = "intfloat/multilingual-e5-small"

    def __init__(self) -> None:
        from fastembed import TextEmbedding
        from fastembed.common.model_description import ModelSource, PoolingType

        if self.MODELO not in {m["model"] for m in TextEmbedding.list_supported_models()}:
            TextEmbedding.add_custom_model(
                model=self.MODELO,
                pooling=PoolingType.MEAN,
                normalization=True,
                sources=ModelSource(hf=self.MODELO),
                dim=384,
                model_file="onnx/model.onnx",
            )
        self.gerador = TextEmbedding(self.MODELO)

    def documentos(self, textos: list[str]) -> np.ndarray:
        return np.array(list(self.gerador.embed([f"passage: {t}" for t in textos], batch_size=16)))

    def consulta(self, texto: str) -> np.ndarray:
        return next(iter(self.gerador.embed([f"query: {texto}"])))


def criar_buscador(embeddings: str) -> Buscador:
    return Buscador(carregar_base(), EmbeddingsLocal() if embeddings == "local" else None)
