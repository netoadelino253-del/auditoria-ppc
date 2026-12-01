"""Orquestra os módulos A, B e C e monta as tabelas usadas na tela, no CSV e no PDF."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

import pandas as pd
from rapidfuzz import fuzz

from .acervo import IndiceAcervo, ItemAcervo, chave_titulo, primeiro_sobrenome
from .parser_pdf import extrair_referencias
from .texto import isbn_para_13
from .validador import validar

# Aumente sempre que mudar a estrutura do Resultado: invalida resultados guardados em cache.
VERSAO_DADOS = "8"

COLUNAS_CSV = [
    "Disciplina", "Tipo de Bibliografia", "Referência Extraída", "Formato Válido?",
    "Presente no Acervo?", "Tipo de Acervo", "Exemplares Físicos (Qtd)",
]


@dataclass
class Resultado:
    referencias: pd.DataFrame     # uma linha por referência citada
    obras: pd.DataFrame           # uma linha por obra (agrupada)
    nao_acervo: pd.DataFrame      # obras/disciplinas fora do acervo
    fora_padrao: pd.DataFrame     # referências com formato inválido
    resumo: dict
    # ID da referência -> campos decompostos pela validação + registros do acervo encontrados
    detalhes: dict = field(default_factory=dict)
    base: pd.DataFrame | None = None      # referências antes da conferência manual
    itens_acervo: int = 0
    acervo_stats: dict = field(default_factory=dict)   # números do acervo inteiro (físico/virtual)
    conferencias: dict = field(default_factory=dict)


SITUACOES = ["Encontrado", "A confirmar", "Não encontrado"]


def _situacao(metodo: str) -> str:
    """Encontrado: mesmo ISBN no acervo. A confirmar: achado só por título/autor (pode ser outra
    edição ou um homônimo — precisa de conferência humana). Não encontrado: nada no acervo."""
    if "ISBN" in metodo:
        return "Encontrado"
    if metodo:
        return "A confirmar"
    return "Não encontrado"


def _agrupar_obras(df: pd.DataFrame) -> pd.Series:
    """Atribui um id de obra a cada referência: mesmo ISBN-13, ou mesmo autor + título parecido."""
    grupos: list[dict] = []           # {id, isbn, sobrenome, titulo}
    ids = []
    for _, r in df.iterrows():
        isbn = isbn_para_13(r["_isbn"]) if r["_isbn"] else ""
        sob, tit = primeiro_sobrenome(r["_autores"]), chave_titulo(r["_titulo"])
        escolhido = None
        for g in grupos:
            if isbn and g["isbn"] == isbn:
                escolhido = g; break
        if escolhido is None and tit:
            for g in grupos:
                if isbn and g["isbn"] and g["isbn"] != isbn:
                    continue   # ISBNs diferentes = edições/obras diferentes
                if g["sobrenome"] == sob and fuzz.token_sort_ratio(g["titulo"], tit) >= 92:
                    escolhido = g; break
        if escolhido is None:
            escolhido = {"id": len(grupos) + 1, "isbn": isbn, "sobrenome": sob, "titulo": tit}
            grupos.append(escolhido)
        elif isbn and not escolhido["isbn"]:
            escolhido["isbn"] = isbn
        ids.append(escolhido["id"])
    return pd.Series(ids, index=df.index)


def _rotulo_obra(autores: str, titulo: str, ano: str) -> str:
    autor = (autores or "").split(";")[0].strip().rstrip(".")
    partes = [p for p in (autor, titulo) if p]
    texto = ". ".join(partes) if partes else "(sem identificação)"
    return f"{texto} ({ano})" if ano else texto


def estatisticas_acervo(acervo: list[ItemAcervo]) -> dict:
    """Quantos títulos estão cadastrados e quantos são físicos/virtuais (com total de exemplares)."""
    fisicos = [it for it in acervo if it.tipo == "Físico"]
    return {
        "acervo_titulos": len(acervo),
        "acervo_fisicos": len(fisicos),
        "acervo_virtuais": len(acervo) - len(fisicos),
        "acervo_exemplares": sum(it.exemplares for it in fisicos),
    }


def processar(pdf_bytes: bytes, acervo: list[ItemAcervo]) -> Resultado:
    refs = extrair_referencias(pdf_bytes)
    indice = IndiceAcervo(acervo)

    linhas = []
    detalhes = {}
    for n, r in enumerate(refs, start=1):
        v = validar(r.referencia)
        c = indice.buscar(v.isbn, v.titulo, v.autores)
        detalhes[n] = {
            "campos": {"Autor(es)": v.autores, "Título": v.titulo, "Edição": v.edicao, "Local": v.local,
                       "Editora": v.editora, "Ano": v.ano, "Volume": v.volume, "ISBN": v.isbn},
            "problemas": v.problemas, "alertas": v.alertas,
            "itens": [{k: val for k, val in asdict(it).items()
                       if k not in ("chave_titulo", "chave_principal", "sobrenome")} for it in c.itens],
        }
        linhas.append({
            "ID": n,
            "Disciplina": r.disciplina,
            "Tipo de Bibliografia": r.tipo,
            "Referência Extraída": r.referencia,
            "Formato Válido?": "Sim" if v.valido else "Não",
            "Presente no Acervo?": "Sim" if c.presente else "Não",
            "Tipo de Acervo": c.tipo,
            "Exemplares Físicos (Qtd)": c.exemplares,
            "Problemas de Formatação": "; ".join(v.problemas),
            "Alertas": "; ".join(v.alertas),
            "ISBN": v.isbn,
            "Correspondência": c.metodo,
            "Situação": _situacao(c.metodo),
            "Categoria": r.categoria,
            "Página": r.pagina,
            "_autores": v.autores, "_titulo": v.titulo, "_ano": v.ano, "_isbn": v.isbn,
        })
    df = pd.DataFrame(linhas)
    if df.empty:
        vazio = pd.DataFrame()
        return Resultado(df, vazio, vazio, vazio, {"referencias": 0, "disciplinas": 0, "obras": 0,
                                                   "validas": 0, "no_acervo": 0, "exemplares": 0,
                                                   "obras_no_acervo": 0, "itens_acervo": len(acervo)},
                         detalhes, base=df, itens_acervo=len(acervo))

    df["_obra"] = _agrupar_obras(df)
    df["ID Obra"] = df["_obra"]
    # Situação da obra = a melhor entre as citações (ex.: uma citação com ISBN encontrado basta)
    melhor = df.groupby("_obra")["Situação"].agg(lambda s: min(s, key=SITUACOES.index))
    df["Situação"] = df["_obra"].map(melhor)
    return consolidar(df, detalhes, len(acervo), acervo_stats=estatisticas_acervo(acervo))


def consolidar(base: pd.DataFrame, detalhes: dict, itens_acervo: int,
               conferencias: dict | None = None, acervo_stats: dict | None = None) -> Resultado:
    """Aplica as conferências manuais (ID Obra -> {"status", "obs"}) e monta obras, pendências e resumo."""
    conferencias = conferencias or {}
    df = base.copy()
    df["Conferência"] = ""
    for oid, conf in conferencias.items():
        m = df["_obra"] == oid
        if not m.any():
            continue
        status, obs = conf.get("status", ""), conf.get("obs", "")
        df.loc[m, "Conferência"] = (f"{status} — {obs}" if obs else status) + " (conferido)"
        if status == "Encontrado":
            df.loc[m, "Situação"] = "Encontrado"
            df.loc[m, "Presente no Acervo?"] = "Sim"
        elif status == "Não encontrado":
            df.loc[m, ["Situação", "Presente no Acervo?", "Tipo de Acervo"]] = ["Não encontrado", "Não", "Inexistente"]
            df.loc[m, "Exemplares Físicos (Qtd)"] = 0
        elif status == "A confirmar":
            df.loc[m, "Situação"] = "A confirmar"

    # ---------- Tabela de obras ----------
    obras = []
    for oid, g in df.groupby("_obra", sort=False):
        primeira = g.iloc[0]
        presente = (g["Presente no Acervo?"] == "Sim").any()
        tipos = set(g.loc[g["Presente no Acervo?"] == "Sim", "Tipo de Acervo"])
        if not tipos:
            tipo = "Inexistente"
        elif len(tipos) == 1:
            tipo = tipos.pop()
        else:
            tipo = "Físico e Virtual"
        obras.append({
            "_obra": oid,
            "ID Obra": oid,
            "IDs": list(g["ID"]),
            "Obra": _rotulo_obra(primeira["_autores"], primeira["_titulo"], primeira["_ano"]),
            "ISBN": next((i for i in g["ISBN"] if i), ""),
            "Disciplinas (Qtd)": g["Disciplina"].nunique(),
            "Citações Básica": int((g["Tipo de Bibliografia"] == "Básica").sum()),
            "Citações Complementar": int((g["Tipo de Bibliografia"] == "Complementar").sum()),
            "Presente no Acervo?": "Sim" if presente else "Não",
            "Situação": g["Situação"].iloc[0],
            "Conferência": g["Conferência"].iloc[0],
            "Tipo de Acervo": tipo,
            "Exemplares Físicos (Qtd)": int(g["Exemplares Físicos (Qtd)"].max()),
            "Formato Válido?": "Sim" if (g["Formato Válido?"] == "Sim").all() else "Não",
            "Disciplinas": ", ".join(sorted(g["Disciplina"].unique())),
            "Referência": primeira["Referência Extraída"],
        })
    df_obras = pd.DataFrame(obras)
    df_obras["Total de Citações"] = df_obras["Citações Básica"] + df_obras["Citações Complementar"]
    df_obras = df_obras.sort_values(["Disciplinas (Qtd)", "Total de Citações", "Obra"],
                                    ascending=[False, False, True]).reset_index(drop=True)

    # ---------- Inconsistências ----------
    nao = df[df["Presente no Acervo?"] == "Não"]
    nao_acervo = (nao.groupby("_obra")
                  .agg(**{"ID": ("ID", "first"),
                          "ID Obra": ("ID Obra", "first"),
                          "Referência": ("Referência Extraída", "first"),
                          "Disciplinas": ("Disciplina", lambda s: ", ".join(sorted(set(s)))),
                          "Básica": ("Tipo de Bibliografia", lambda s: int((s == "Básica").sum())),
                          "Complementar": ("Tipo de Bibliografia", lambda s: int((s == "Complementar").sum()))})
                  .reset_index(drop=True)
                  .sort_values(["Básica", "Complementar"], ascending=False)
                  .reset_index(drop=True))

    fora_padrao = (df[df["Formato Válido?"] == "Não"]
                   [["ID", "Disciplina", "Tipo de Bibliografia", "Referência Extraída", "Problemas de Formatação"]]
                   .reset_index(drop=True))

    resumo = {
        "referencias": len(df),
        "disciplinas": df["Disciplina"].nunique(),
        "obras": len(df_obras),
        "validas": int((df["Formato Válido?"] == "Sim").sum()),
        "no_acervo": int((df["Presente no Acervo?"] == "Sim").sum()),
        "obras_no_acervo": int((df_obras["Presente no Acervo?"] == "Sim").sum()),
        "exemplares": int(df_obras["Exemplares Físicos (Qtd)"].sum()),
        "itens_acervo": itens_acervo,
        **(acervo_stats or {}),
        "obras_encontradas": int((df_obras["Situação"] == "Encontrado").sum()),
        "obras_a_confirmar": int((df_obras["Situação"] == "A confirmar").sum()),
        "obras_nao_encontradas": int((df_obras["Situação"] == "Não encontrado").sum()),
        "conferidas": len([k for k in conferencias if k in set(df["_obra"])]),
        "basicas": int((df["Tipo de Bibliografia"] == "Básica").sum()),
        "complementares": int((df["Tipo de Bibliografia"] == "Complementar").sum()),
    }
    df = df.drop(columns=[c for c in df.columns if c.startswith("_")])
    return Resultado(df, df_obras.drop(columns=["_obra"]), nao_acervo, fora_padrao, resumo, detalhes,
                     base=base, itens_acervo=itens_acervo, conferencias=dict(conferencias),
                     acervo_stats=dict(acervo_stats or {}))


def gerar_csv(res: Resultado, completo: bool = True) -> bytes:
    """CSV com ';' e BOM UTF-8 para abrir direto no Excel em português."""
    colunas = ([c for c in res.referencias.columns if c not in ("ID", "ID Obra")]
               if completo else COLUNAS_CSV)
    return res.referencias[colunas].to_csv(index=False, sep=";").encode("utf-8-sig")

