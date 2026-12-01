"""Módulo B — Validação da formatação da referência (ABNT NBR 6023, requisitos mínimos).

Cada referência é decomposta em campos:
    AUTOR(ES). Título: subtítulo. Edição. Local: Editora, Ano. Volume. ISBN.

* "problemas" -> campo obrigatório ausente ou errado (torna o formato INVÁLIDO);
* "alertas"   -> desvios leves de padronização (não invalidam, mas aparecem no relatório).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .texto import ISBN_LABEL_RE, ISBN_ROTULO_RE, ISBN_SOLTO_RE, isbn_valido, limpar_isbn

MAI = "A-ZÀ-ÝÇ"
RE_SOBRENOME = re.compile(rf"^\s*[{MAI}][{MAI}'\-]+(?:\s+[{MAI}'\-]+)*\s*,\s*\S")
RE_ENTIDADE = re.compile(rf"^\s*[{MAI}][{MAI}\s'\-]{{2,}}\.\s")             # ENTIDADE. Título
RE_ENTRADA_TITULO = re.compile(rf"^\s*[{MAI}]{{2,}}\s+[a-zà-ÿ]")              # TÍTULO sem autor
RE_APA = re.compile(r"^[^.]{2,80}?\(\s*\d{4}\s*\)")                            # Autor (2005).
RE_FIM_AUTOR = re.compile(r"\.,?\s+(?=\S)")
RE_INICIAL = re.compile(rf"^[{MAI}]\.")
RE_EDICAO = re.compile(r"\b(\d+)\s*(\.|ª|a|º)?\s*(ed\.|edi[çc][ãa]o|ed\b)", re.IGNORECASE)
RE_EDICAO_ABNT = re.compile(r"\b\d+\.\s?ed\.")
RE_ANO = r"(?:c|\[|©)?\s*(?:1[5-9]\d{2}|20[0-4]\d)\]?\??|\[\d{3}-\??\]|\[s\.\s?d\.?\]"
RE_IMPRENTA = re.compile(
    rf"(?P<local>\[S\.\s?l\.\]|[{MAI}][^:;.,\d]{{1,45}}?)\s*:\s*"
    rf"(?P<editora>\[s\.\s?n\.\]|[^,:;]{{2,90}}?)\s*,\s*(?P<ano>{RE_ANO})",
)
RE_ANO_SOLTO = re.compile(r"\b(1[5-9]\d{2}|20[0-4]\d)\b")
RE_VOLUME = re.compile(r"\b(?:v\.|vol\.?|volume)\s*(\d+|[IVX]+)\b|\b(\d+)\s*v\.", re.IGNORECASE)
RE_URL = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)


@dataclass
class Validacao:
    autores: str = ""
    titulo: str = ""
    edicao: str = ""
    local: str = ""
    editora: str = ""
    ano: str = ""
    volume: str = ""
    isbn: str = ""                 # ISBN limpo (só dígitos), se houver
    problemas: list[str] = field(default_factory=list)
    alertas: list[str] = field(default_factory=list)

    @property
    def valido(self) -> bool:
        return not self.problemas


def _separar_autores(ref: str) -> tuple[str, str]:
    """Devolve (bloco_de_autores, resto). O bloco termina no primeiro '. ' que não seja
    seguido de outra inicial (ex.: 'SIMMONS, C. H. Desenho' termina depois de 'H.')."""
    for m in RE_FIM_AUTOR.finditer(ref):
        seguinte = ref[m.end():]
        if RE_INICIAL.match(seguinte):
            continue
        # Ainda dentro da lista de autores? (ex.: "JR., E. Russel J.; et al. Título")
        trecho = re.split(r"\.\s", seguinte, maxsplit=1)[0]
        if ";" in trecho:
            continue
        return ref[: m.start() + 1].strip(), seguinte.strip()
    return "", ref


def validar(ref: str) -> Validacao:
    v = Validacao()
    texto = re.sub(r"\s+", " ", ref).strip()
    sem_url = RE_URL.sub("", texto)

    # ---------- ISBN ----------
    rotulado = ISBN_LABEL_RE.search(texto)
    if rotulado:
        v.isbn = limpar_isbn(rotulado.group(1))
        if not isbn_valido(v.isbn):
            v.problemas.append(f"ISBN inválido (dígito verificador não confere: {rotulado.group(1).strip()})")
    elif ISBN_ROTULO_RE.search(texto):
        numero = ISBN_ROTULO_RE.search(texto).group(1).strip()
        qtd = len(limpar_isbn(numero))
        v.problemas.append(f"ISBN com {qtd} dígitos (deve ter 10 ou 13): {numero}")
    else:
        solto = ISBN_SOLTO_RE.search(texto)
        if solto and isbn_valido(solto.group(1)):
            v.isbn = limpar_isbn(solto.group(1))
            if not RE_URL.search(texto) or solto.group(1) in sem_url:
                v.alertas.append("ISBN sem o rótulo 'ISBN'")

    # ---------- Autoria ----------
    if RE_APA.match(texto):
        v.problemas.append("Formato autor-data (APA) — ABNT exige AUTOR. Título. Local: Editora, Ano.")
    autores, resto = _separar_autores(sem_url)
    if RE_SOBRENOME.match(texto):
        v.autores = autores
        if autores.endswith(".,") or re.match(rf"^[^.]*\.,", texto):
            v.alertas.append("Pontuação após o autor fora do padrão (use '.' e não '.,')")
    elif RE_ENTIDADE.match(texto):
        v.autores = autores
    elif RE_ENTRADA_TITULO.match(texto):
        v.alertas.append("Entrada pelo título (obra sem autor indicado)")
        resto = sem_url
    else:
        primeira = texto.split(",")[0].split(" ")[0]
        if primeira and not primeira.isupper():
            v.problemas.append("Sobrenome do autor deve vir em MAIÚSCULAS seguido de vírgula")
        else:
            v.problemas.append("Autoria ausente ou fora do padrão (SOBRENOME, Nome.)")
        resto = resto or sem_url

    # ---------- Título ----------
    m_tit = re.match(r"^(.{3,}?)\.(?:\s|$)", resto)
    if m_tit and not RE_IMPRENTA.match(m_tit.group(1)):
        v.titulo = m_tit.group(1).strip(" .,")
        depois_titulo = resto[m_tit.end():]
    else:
        v.titulo = resto.split(",")[0].strip(" .") if resto else ""
        depois_titulo = resto
    v.titulo = re.sub(r",?\s*\d+\s*[ªa]\.?\s*edi[çc][ãa]o\.?$", "", v.titulo, flags=re.IGNORECASE).strip(" .,")
    if len(v.titulo) < 3:
        v.problemas.append("Título ausente")

    # ---------- Edição ----------
    m_ed = RE_EDICAO.search(depois_titulo) or RE_EDICAO.search(sem_url)
    if m_ed:
        v.edicao = m_ed.group(0)
        if not RE_EDICAO_ABNT.search(sem_url):
            v.alertas.append(f"Edição fora do padrão ABNT ('{m_ed.group(0)}' → use '{m_ed.group(1)}. ed.')")

    # ---------- Local: Editora, Ano ----------
    m_imp = RE_IMPRENTA.search(depois_titulo) or RE_IMPRENTA.search(sem_url)
    if m_imp:
        v.local = m_imp.group("local").strip()
        v.editora = m_imp.group("editora").strip()
        v.ano = m_imp.group("ano").strip()
        if re.match(r"^\d+\.?\s?ed", v.local):
            v.problemas.append("Local de publicação ausente")
    else:
        anos = RE_ANO_SOLTO.findall(sem_url)
        if anos:
            v.ano = anos[-1]
        tem_dois_pontos = re.search(rf"[{MAI}][a-zà-ÿ]+(?:\s[\wÀ-ÿ]+)*\s*:\s*\S", depois_titulo)
        if not tem_dois_pontos:
            v.problemas.append("Local de publicação ausente (formato 'Local: Editora, Ano')")
        else:
            v.problemas.append("Editora ausente ou imprenta fora do padrão ('Local: Editora, Ano')")
        if not anos and not re.search(r"\[s\.\s?d\.?\]", sem_url):
            v.problemas.append("Ano de publicação ausente")

    # ---------- Volume ----------
    m_vol = RE_VOLUME.search(sem_url)
    if m_vol:
        v.volume = m_vol.group(0)

    if RE_URL.search(texto) and not re.search(r"Dispon[íi]vel em\s*:", texto, re.IGNORECASE):
        v.alertas.append("Documento online sem 'Disponível em:' e 'Acesso em:'")

    return v
