"""Módulo C — Cruzamento das referências com a base do acervo (JSON).

Ordem de comparação:
1. ISBN (convertido para ISBN-13) — correspondência exata;
2. Título + sobrenome do primeiro autor — correspondência aproximada (rapidfuzz),
   para obras citadas sem ISBN ou com o ISBN de outra edição.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz

from .texto import isbn_para_13, isbn_valido, limpar_isbn, normalizar

ALIASES = {
    "titulo": ["titulo", "título", "title", "nome", "obra"],
    "subtitulo": ["subtitulo", "subtítulo", "subtitle"],
    "autor": ["autor", "autores", "autor (a)", "autor(a)", "autor(es)", "author", "authors"],
    "editora": ["editora", "editora/selo", "publisher", "imprenta"],
    "ano": ["ano", "ano de publicação", "ano de publicacao", "year", "ano_publicacao"],
    "isbn": ["isbn", "isbn13", "isbn_13", "isbn10"],
    "tipo": ["tipo", "type", "formato", "tipo_acervo"],
    "abnt": ["abnt", "referencia", "referência", "referencia_abnt"],
    "capa": ["imagem da capa", "capa", "imagem_capa", "cover", "imagem"],
    "localizacao": ["localizacao", "localização", "chamada", "location"],
    "exemplares": ["exemplares", "quantidade", "qtd", "qtd_exemplares", "exemplares_fisicos",
                   "exemplares_disponiveis", "quantidade_exemplares", "copies"],
}
LIMIAR_TITULO = 86


@dataclass
class ItemAcervo:
    titulo: str
    autor: str
    editora: str
    ano: str
    isbn13: str
    tipo: str          # "Físico" | "Virtual"
    exemplares: int
    capa: str = ""
    localizacao: str = ""
    abnt: str = ""
    problemas: tuple = ()        # inconsistências do próprio cadastro (aba Qualidade do acervo)
    chave_titulo: str = ""       # título + subtítulo, normalizado
    chave_principal: str = ""    # só o título principal, normalizado
    sobrenome: str = ""


@dataclass
class Correspondencia:
    presente: bool = False
    tipo: str = "Inexistente"      # Físico | Virtual | Físico e Virtual | Inexistente
    exemplares: int = 0
    metodo: str = ""               # ISBN | Título/autor
    itens: list[ItemAcervo] = field(default_factory=list)


def _campo(reg: dict, nome: str):
    chaves = {k.lower().strip(): v for k, v in reg.items()}
    for alias in ALIASES[nome]:
        if alias in chaves and chaves[alias] not in (None, ""):
            return chaves[alias]
    return ""


def _tipo(valor: str) -> str:
    v = normalizar(str(valor))
    if any(p in v for p in ("virt", "ebook", "e book", "digital", "eletron", "online")):
        return "Virtual"
    return "Físico"


SUFIXOS = {"junior", "jr", "filho", "neto", "sobrinho", "segundo"}


def primeiro_sobrenome(autor: str) -> str:
    """Sobrenome do primeiro autor, normalizado. Aceita 'SOBRENOME, Nome' e 'Nome Sobrenome'."""
    primeiro = re.split(r";", autor or "")[0].strip()
    if not primeiro:
        return ""
    if "," in primeiro:
        palavras = normalizar(primeiro.split(",")[0]).split()
        return palavras[0] if palavras else ""
    palavras = [w for w in normalizar(re.sub(r"\(.*?\)", "", primeiro)).split() if len(w) > 1]
    while len(palavras) > 1 and palavras[-1] in SUFIXOS:
        palavras.pop()
    return palavras[-1] if palavras else ""


def chave_titulo(titulo: str, so_principal: bool = False) -> str:
    """Título normalizado (sem acentos/pontuação/volume/edição). Com so_principal=True,
    descarta o subtítulo (o que vem depois de ':')."""
    t = titulo or ""
    if so_principal:
        t = t.split(":")[0]
    t = normalizar(t)
    t = re.sub(r"\b(v|vol|volume)\b ?(\d+|[ivx]+)?|\b\d+ ?(a|ª)? ?(ed|edicao)\b", "", t)
    return re.sub(r"\s+", " ", t).strip()


RE_ANO = re.compile(r"\b(1[5-9]\d{2}|20[0-4]\d)\b")


def carregar_acervo(dados: bytes | str) -> list[ItemAcervo]:
    bruto = json.loads(dados.decode("utf-8-sig") if isinstance(dados, bytes) else dados)
    if isinstance(bruto, dict):
        lista = next((v for v in bruto.values() if isinstance(v, list)), [])
    else:
        lista = bruto
    itens = []
    for reg in lista:
        if not isinstance(reg, dict):
            continue
        try:
            qtd = int(float(str(_campo(reg, "exemplares") or 0).strip() or 0))
        except (TypeError, ValueError):
            qtd = 0
        isbn = limpar_isbn(str(_campo(reg, "isbn")))
        principal = str(_campo(reg, "titulo")).strip().rstrip(":;.,/ ").strip()
        sub = str(_campo(reg, "subtitulo")).strip().rstrip(".; ")
        autor = _campo(reg, "autor")
        if isinstance(autor, list):
            autor = "; ".join(map(str, autor))
        autor = str(autor).strip()
        problemas = []
        if not principal:
            problemas.append("Sem título")
            # Obras sem autor catalogadas pelo título: o título foi parar no campo de autor
            # (ex.: AUTOR = "MANUAL de catalogação."). Recupera o título para a busca funcionar.
            if re.match(r"^[A-ZÀ-ÝÇ]{2,}\s+[a-zà-ÿ]", autor):
                principal, autor = autor.rstrip(":;.,/ "), ""
                problemas[-1] = "Sem título (título no campo de autor)"
        titulo = f"{principal}: {sub}" if sub else principal
        editora = str(_campo(reg, "editora"))
        ano = str(_campo(reg, "ano")) or next(iter(RE_ANO.findall(editora)), "")
        tipo = _tipo(_campo(reg, "tipo"))
        isbn_txt = str(_campo(reg, "isbn")).strip()
        if not autor and not problemas:
            problemas.append("Sem autor")
        if not isbn_txt:
            problemas.append("Sem ISBN")
        elif not isbn_valido(isbn):
            problemas.append("ISBN inválido")
        if not ano:
            problemas.append("Sem ano")
        if tipo == "Físico" and not str(_campo(reg, "localizacao")).strip():
            problemas.append("Físico sem localização")
        item = ItemAcervo(
            titulo=titulo, autor=str(autor), editora=editora, ano=ano,
            isbn13=isbn_para_13(isbn) if len(isbn) in (10, 13) else "",
            tipo=tipo, exemplares=max(qtd, 0) if tipo == "Físico" else 0,
            capa=str(_campo(reg, "capa")).strip(), localizacao=str(_campo(reg, "localizacao")).strip(),
            abnt=re.sub(r"<[^>]+>", "", str(_campo(reg, "abnt"))).strip(), problemas=tuple(problemas),
        )
        item.chave_titulo = chave_titulo(titulo)
        item.chave_principal = chave_titulo(principal)
        item.sobrenome = primeiro_sobrenome(item.autor)
        itens.append(item)
    return itens


class IndiceAcervo:
    """Índices em memória: por ISBN-13, por sobrenome do 1º autor e por título exato."""

    def __init__(self, itens: list[ItemAcervo]):
        self.itens = itens
        self.por_isbn: dict[str, list[int]] = {}
        self.por_sobrenome: dict[str, list[int]] = {}
        self.por_titulo: dict[str, list[int]] = {}
        for i, it in enumerate(itens):
            if it.isbn13:
                self.por_isbn.setdefault(it.isbn13, []).append(i)
            if it.sobrenome:
                self.por_sobrenome.setdefault(it.sobrenome, []).append(i)
            for chave in {it.chave_titulo, it.chave_principal}:
                if chave:
                    self.por_titulo.setdefault(chave, []).append(i)

    def _por_titulo_autor(self, titulo: str, autores: str) -> set[int]:
        chave = chave_titulo(titulo)
        principal = chave_titulo(titulo, so_principal=True)
        sobrenome = primeiro_sobrenome(autores)
        if not chave:
            return set()
        achados: set[int] = set()
        if sobrenome and sobrenome in self.por_sobrenome:
            # Mesmo autor: compara o título (completo ou só o principal) de forma aproximada
            idxs = self.por_sobrenome[sobrenome]
            for i in idxs:
                it = self.itens[i]
                # Só ignora o subtítulo quando um dos lados não tem subtítulo; se os dois
                # têm, eles precisam bater (evita juntar volumes de uma mesma série).
                acervo_sem_sub = it.chave_titulo == it.chave_principal
                ref_sem_sub = chave == principal
                nota = max(fuzz.token_sort_ratio(chave, it.chave_titulo),
                           fuzz.token_sort_ratio(principal, it.chave_titulo)
                           if acervo_sem_sub and len(principal) > 8 else 0,
                           fuzz.token_sort_ratio(chave, it.chave_principal)
                           if ref_sem_sub and len(chave) > 8 else 0)
                if nota >= LIMIAR_TITULO:
                    achados.add(i)
        if not achados:
            # Título idêntico, com autor compatível ou ausente no cadastro
            for k in {chave, principal}:
                if len(k) > 12:
                    for i in self.por_titulo.get(k, []):
                        it = self.itens[i]
                        if k == principal != chave and it.chave_titulo != it.chave_principal:
                            continue
                        s2 = self.itens[i].sobrenome
                        if not sobrenome or not s2 or fuzz.ratio(sobrenome, s2) >= 85:
                            achados.add(i)
        return achados

    def buscar(self, isbn: str, titulo: str, autores: str) -> Correspondencia:
        por_isbn = set(self.por_isbn.get(isbn_para_13(isbn), [])) if isbn else set()
        por_titulo = self._por_titulo_autor(titulo, autores) if titulo else set()
        idxs = por_isbn | por_titulo
        if not idxs:
            return Correspondencia()
        metodo = ("ISBN + título/autor" if por_isbn and (por_titulo - por_isbn)
                  else "ISBN" if por_isbn else "Título/autor")
        achados = [self.itens[i] for i in sorted(idxs)]
        tipos = {it.tipo for it in achados}
        tipo = "Físico e Virtual" if len(tipos) > 1 else tipos.pop()
        exemplares = sum(it.exemplares for it in achados if it.tipo == "Físico")
        return Correspondencia(True, tipo, exemplares, metodo, achados)
