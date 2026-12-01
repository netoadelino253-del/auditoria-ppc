"""Módulo A — Extração e parser do ementário em PDF.

Estratégia:
1. Lê cada página com pdfplumber, linha a linha, guardando a posição horizontal (x0).
2. Remove cabeçalhos/rodapés repetidos (linhas que aparecem em muitas páginas e números de página).
3. Percorre as linhas como uma máquina de estados:
   - "Componente Curricular" -> a próxima linha é o nome da disciplina;
   - "BIBLIOGRAFIA BÁSICA" / "BIBLIOGRAFIA COMPLEMENTAR" -> liga a coleta de referências;
   - "Componente Curricular", "Ementa", "Carga Horária" etc. -> encerra a coleta.
4. Dentro da bibliografia, cada referência começa na margem e as linhas de continuação
   ficam recuadas (recuo francês). É isso que separa uma referência da outra, inclusive
   quando ela atravessa a quebra de página.
"""
from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass, asdict

import pdfplumber

RE_COMPONENTE = re.compile(r"^\s*Componente\s+Curricular\s*:?\s*(.*)$", re.IGNORECASE)
RE_BIB = re.compile(r"^\s*BIBLIOGRAFIA\s+(B[ÁA]SICA|COMPLEMENTAR)\b\s*:?\s*(.*)$", re.IGNORECASE)
RE_FIM_BIB = re.compile(
    r"^\s*(Componente\s+Curricular|Unidade\s+Acad[êe]mica|Carga\s+Hor[áa]ria|Ementa\b|"
    r"\d+\.\s+DISCIPLINAS|AP[ÊE]NDICE\b)",
    re.IGNORECASE,
)
RE_SECAO_CATEGORIA = re.compile(r"^\s*\d+\.\s+DISCIPLINAS\s+(\w+)", re.IGNORECASE)
RE_NUM_PAGINA = re.compile(r"^\s*[\^\-–]?\s*\d{1,4}\s*[\^\-–]?\s*$")
# Início típico de referência: SOBRENOME, ... | ENTIDADE - ... | ENTIDADE. ...
RE_INICIO_REF = re.compile(
    r"^(?:[A-ZÀ-ÝÇ][A-ZÀ-ÝÇ'\-_]+(?:\s+[A-ZÀ-ÝÇ'\-_]+)*\s*[,\.\-–:(]"   # SOBRENOME, | ENTIDADE:
    r"|[A-ZÀ-ÝÇ][\wÀ-ÿ'\-]+,\s+[A-ZÀ-ÝÇ]"                                # Sobrenome, N.
    r"|[A-ZÀ-ÝÇ][\wÀ-ÿ'\-]+\s*\(\d{4}\))"                                # Autor (2005)
)
# Duas referências coladas na mesma linha: "... 2006. DREY, Rafaela ..."
RE_REF_COLADA = re.compile(r"(?<=\d{4}\.)\s+(?=[A-ZÀ-ÝÇ]{2}[A-ZÀ-ÝÇ'\-]*,\s+[A-ZÀ-ÝÇ][a-zà-ÿ])")
RECUO_MIN = 8.0  # pontos de diferença para considerar a linha como continuação


@dataclass
class Referencia:
    disciplina: str
    tipo: str          # "Básica" | "Complementar"
    referencia: str
    pagina: int
    categoria: str     # "Obrigatória" | "Optativa" | ""

    def to_dict(self):
        return asdict(self)


@dataclass
class _Linha:
    texto: str
    x0: float
    pagina: int
    margem: bool  # está na faixa de cabeçalho/rodapé da página


def _ler_linhas(pdf_bytes: bytes) -> list[_Linha]:
    paginas: list[list[_Linha]] = []
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for num, page in enumerate(pdf.pages, start=1):
            linhas = []
            h = float(page.height)
            for l in page.extract_text_lines(layout=False, strip=True):
                texto = re.sub(r"\s+", " ", l["text"]).strip()
                if texto:
                    margem = l["top"] < h * 0.13 or l["bottom"] > h * 0.90
                    linhas.append(_Linha(texto, float(l["x0"]), num, margem))
            paginas.append(linhas)

    # Cabeçalhos/rodapés: textos que se repetem em mais de 30% das páginas
    contagem = Counter(t for pag in paginas for t in {l.texto for l in pag if l.margem})
    limite = max(3, int(len(paginas) * 0.3))
    repetidos = {t for t, n in contagem.items() if n >= limite and not RE_BIB.match(t)
                 and not RE_COMPONENTE.match(t) and not RE_FIM_BIB.match(t)}

    saida = []
    for pag in paginas:
        for l in pag:
            if l.margem and (l.texto in repetidos or RE_NUM_PAGINA.match(l.texto)):
                continue
            saida.append(l)
    return saida


def _juntar(partes: list[str]) -> str:
    texto = ""
    for p in partes:
        if not texto:
            texto = p
        elif texto.endswith("-"):
            texto += p          # palavra/ISBN hifenizado na quebra de linha
        else:
            texto += " " + p
    return re.sub(r"\s+", " ", texto).strip()


def extrair_referencias(pdf_bytes: bytes) -> list[Referencia]:
    linhas = _ler_linhas(pdf_bytes)
    refs: list[Referencia] = []

    disciplina = ""
    categoria = ""
    tipo: str | None = None
    esperando_nome = False
    atual: list[str] = []
    atual_pag = 0
    x_inicio: float | None = None

    def fechar():
        nonlocal atual
        if atual and tipo and disciplina:
            texto = _juntar(atual)
            for parte in RE_REF_COLADA.split(texto):
                parte = parte.strip()
                if len(parte) > 8:
                    refs.append(Referencia(disciplina, tipo, parte, atual_pag, categoria))
        atual = []

    for i, l in enumerate(linhas):
        t = l.texto

        m_cat = RE_SECAO_CATEGORIA.match(t)
        if m_cat:
            fechar(); tipo = None
            palavra = m_cat.group(1).upper()
            categoria = "Optativa" if palavra.startswith("OPTATIV") else "Obrigatória"
            continue

        m_comp = RE_COMPONENTE.match(t)
        if m_comp:
            fechar(); tipo = None
            resto = m_comp.group(1).strip()
            if resto:
                disciplina = resto.upper(); esperando_nome = False
            else:
                esperando_nome = True
            continue

        if esperando_nome:
            disciplina = t.strip().upper()
            esperando_nome = False
            continue

        m_bib = RE_BIB.match(t)
        if m_bib:
            fechar()
            tipo = "Básica" if m_bib.group(1).upper().startswith("B") else "Complementar"
            x_inicio = None
            resto = m_bib.group(2).strip()
            if resto:
                atual = [resto]; atual_pag = l.pagina; x_inicio = l.x0
            continue

        if RE_FIM_BIB.match(t):
            fechar(); tipo = None
            continue

        if tipo is None:
            continue

        # ---- dentro de uma bibliografia ----
        if x_inicio is None or not atual:
            novo = True
        elif l.x0 > x_inicio + RECUO_MIN:
            novo = False                      # linha recuada = continuação
        else:
            # Mesma margem: é nova referência quando a linha tem cara de início de
            # referência, ou quando a anterior terminou em ponto e esta não começa
            # com minúscula / colchete / parêntese (ex.: "[recurso eletrônico]").
            anterior = atual[-1]
            continua = bool(re.match(r"^[a-zà-ÿ\[\(0-9]", t))
            novo = bool(RE_INICIO_REF.match(t)) or (anterior.endswith(".") and not continua)
        if novo:
            fechar()
            atual = [t]; atual_pag = l.pagina; x_inicio = l.x0
        else:
            atual.append(t)

    fechar()
    return refs
