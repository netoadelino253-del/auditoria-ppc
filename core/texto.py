"""Funções utilitárias de texto e ISBN usadas por todos os módulos."""
from __future__ import annotations

import re
import unicodedata

ISBN_LABEL_RE = re.compile(r"ISBN(?:-1[03])?[:\s]*((?:97[89][\s\-]?)?(?:\d[\s\-]?){9}[\dXx])(?![\dXx\-])",
                           re.IGNORECASE)
# Rótulo "ISBN" seguido de um número com quantidade errada de dígitos
ISBN_ROTULO_RE = re.compile(r"ISBN(?:-1[03])?[:\s]*([\d\-\s]{8,22}[\dXx])", re.IGNORECASE)
# Sequência solta de 10 ou 13 dígitos (com ou sem hífens) que parece um ISBN sem o rótulo
ISBN_SOLTO_RE = re.compile(r"(?<![\d\-])((?:97[89][\-]?)(?:\d[\-]?){9}\d|\d{9}[\dXx])(?![\d\-])")


def sem_acentos(texto: str) -> str:
    nfkd = unicodedata.normalize("NFKD", texto)
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def normalizar(texto: str) -> str:
    """Minúsculas, sem acentos, sem pontuação, espaços simples."""
    texto = sem_acentos(texto or "").lower()
    texto = re.sub(r"[^a-z0-9 ]+", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def limpar_isbn(isbn: str) -> str:
    return re.sub(r"[^0-9Xx]", "", isbn or "").upper()


def isbn_valido(isbn: str) -> bool:
    """Confere o dígito verificador de um ISBN-10 ou ISBN-13."""
    d = limpar_isbn(isbn)
    if len(d) == 10:
        if not d[:9].isdigit() or not (d[9].isdigit() or d[9] == "X"):
            return False
        total = sum((10 - i) * int(c) for i, c in enumerate(d[:9]))
        total += 10 if d[9] == "X" else int(d[9])
        return total % 11 == 0
    if len(d) == 13 and d.isdigit():
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(d[:12]))
        return (10 - total % 10) % 10 == int(d[12])
    return False


def isbn_para_13(isbn: str) -> str:
    """Converte ISBN-10 em ISBN-13 (chave única de comparação). Mantém o original se não der."""
    d = limpar_isbn(isbn)
    if len(d) == 13:
        return d
    if len(d) == 10 and d[:9].isdigit():
        base = "978" + d[:9]
        total = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(base))
        return base + str((10 - total % 10) % 10)
    return d
