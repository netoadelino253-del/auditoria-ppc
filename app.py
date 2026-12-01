"""Sistema de Auditoria e Análise de Bibliografia de PPCs — interface web (Streamlit).

Executar:  streamlit run app.py
"""
from __future__ import annotations

import hashlib
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from core.acervo import carregar_acervo
from core.analise import COLUNAS_CSV, Resultado, gerar_csv, processar
from core.relatorio_pdf import gerar_pdf

RAIZ = Path(__file__).parent
EXEMPLO_PDF = RAIZ / "dados_exemplo" / "ementario_engenharia_mecanica.pdf"
EXEMPLO_JSON = RAIZ / "dados_exemplo" / "acervo.json"

LARANJA = "#F28C28"
CHUMBO_GRID = "#3A3F44"
TEXTO_EIXO = "#AEB4BA"

st.set_page_config(page_title="Auditoria de Bibliografia · PPC", page_icon="📚", layout="wide")
st.markdown(f"<style>{(RAIZ / 'assets' / 'style.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


# ------------------------------------------------------------------ processamento
@st.cache_data(show_spinner=False, max_entries=8)
def _processar(pdf_bytes: bytes, json_bytes: bytes, _chave: str) -> Resultado:
    return processar(pdf_bytes, carregar_acervo(json_bytes))


@st.cache_data(show_spinner=False, max_entries=8)
def _pdf(_res: Resultado, chave: str, nome_pdf: str, nome_json: str) -> bytes:
    return gerar_pdf(_res, nome_pdf, nome_json)


def _hash(*partes: bytes) -> str:
    h = hashlib.sha1()
    for p in partes:
        h.update(p)
    return h.hexdigest()


# ------------------------------------------------------------------ componentes visuais
def secao(num: str, titulo: str, sub: str = ""):
    st.markdown(f'<div class="secao"><span class="num">{num}</span>{titulo}'
                f'<span class="sub">{sub}</span></div>', unsafe_allow_html=True)


def kpi(rotulo: str, valor, det: str = "", pct: float | None = None, destaque=False) -> str:
    barra = f'<div class="barra"><i style="width:{max(0, min(100, pct)):.0f}%"></i></div>' if pct is not None else ""
    return (f'<div class="kpi{" destaque" if destaque else ""}"><div class="rotulo">{rotulo}</div>'
            f'<div class="valor">{valor}</div><div class="det">{det}</div>{barra}</div>')


def grafico_barras(df: pd.DataFrame, cat: str, val: str, titulo_val: str, limite_rotulo: int = 330,
                   tooltip_extra: list | None = None, ordenar=True):
    y = alt.Y(f"{cat}:N", sort="-x" if ordenar else None, title=None,
              axis=alt.Axis(labelLimit=limite_rotulo, labelColor=TEXTO_EIXO, labelFontSize=11.5, ticks=False, domain=False,
                            labelOverlap=False, labelPadding=8))
    base = alt.Chart(df).encode(
        y=y,
        x=alt.X(f"{val}:Q", title=titulo_val,
                axis=alt.Axis(labelColor=TEXTO_EIXO, titleColor=TEXTO_EIXO, gridColor=CHUMBO_GRID,
                              domain=False, tickCount=5, titleFontWeight="normal", format="d")),
        tooltip=[alt.Tooltip(f"{cat}:N", title="Item"), alt.Tooltip(f"{val}:Q", title=titulo_val)]
        + (tooltip_extra or []),
    )
    barras = base.mark_bar(color=LARANJA, cornerRadiusEnd=4, height={"band": 0.62})
    rotulos = base.mark_text(align="left", dx=5, color="#E6E7E8", fontSize=11).encode(text=f"{val}:Q")
    return ((barras + rotulos).properties(height=alt.Step(30))
            .configure_view(strokeWidth=0).configure(background="transparent"))


def cabecalho_card(titulo: str, desc: str = ""):
    st.markdown(f'<div class="card-h"><h4>{titulo}</h4><div class="desc">{desc}</div></div>', unsafe_allow_html=True)


def tela_vazia():
    st.markdown("""
    <div class="vazio">
      <div class="grande">Envie o ementário (PDF) e a base do acervo (JSON) para começar</div>
      Ou clique em <b>Usar arquivos de exemplo</b> para ver o sistema funcionando com o ementário de Engenharia Mecânica.
      <div class="passos">
        <div class="passo"><div class="l">MÓDULO A</div><div class="t">Extração do PDF</div>
          <div class="d">Identifica disciplinas, bibliografia básica e complementar e separa cada referência.</div></div>
        <div class="passo"><div class="l">MÓDULO B</div><div class="t">Validação ABNT</div>
          <div class="d">Confere autor, título, edição, local, editora, ano, volume e ISBN.</div></div>
        <div class="passo"><div class="l">MÓDULO C</div><div class="t">Cruzamento com o acervo</div>
          <div class="d">Busca por ISBN e, na falta dele, por título e autor (comparação aproximada).</div></div>
        <div class="passo"><div class="l">MÓDULO D</div><div class="t">Relatórios</div>
          <div class="d">Planilha detalhada (.csv) e relatório gerencial (.pdf) para download.</div></div>
      </div>
    </div>""", unsafe_allow_html=True)


# ------------------------------------------------------------------ cabeçalho
st.markdown("""
<div class="hero">
  <div class="eyebrow">Biblioteca Universitária · Auditoria de PPC</div>
  <h1>Análise de <em class="laranja">Bibliografia</em> dos Projetos Pedagógicos</h1>
  <p>Leia o ementário do curso, valide o padrão das referências e descubra o que já existe no acervo
     físico e virtual, e o que falta adquirir.</p>
  <div class="chips">
    <span class="chip"><b>PDF</b>ementário</span>
    <span class="chip"><b>JSON</b>acervo</span>
    <span class="chip"><b>CSV</b>planilha detalhada</span>
    <span class="chip"><b>PDF</b>relatório gerencial</span>
  </div>
</div>""", unsafe_allow_html=True)

# ------------------------------------------------------------------ entrada
secao("1", "Arquivos de entrada", "ementário do curso e base do acervo")
c1, c2 = st.columns(2, gap="medium")
with c1:
    up_pdf = st.file_uploader("Ementário (PDF)", type=["pdf"], key="pdf",
                              help="PDF com as disciplinas, ementas e bibliografias básica e complementar.")
with c2:
    up_json = st.file_uploader("Base do acervo (JSON)", type=["json"], key="json",
                               help="Lista de obras com título, autor, editora, ano, ISBN, tipo (Físico/Virtual) "
                                    "e quantidade de exemplares.")

b1, b2, _ = st.columns([1.1, 1.3, 3])
with b1:
    processar_click = st.button("Processar arquivos", type="primary", width="stretch",
                                disabled=not (up_pdf and up_json))
with b2:
    exemplo_click = st.button("Usar arquivos de exemplo", width="stretch")

with st.expander("Formato esperado do JSON do acervo"):
    st.code("""{
  "acervo": [
    {"titulo": "Cálculo", "autor": "STEWART, James", "editora": "Cengage Learning",
     "ano": 2022, "isbn": "9786555584011", "tipo": "Físico", "exemplares": 8},
    {"titulo": "Projeto de máquinas", "autor": "NORTON, Robert L.", "editora": "Bookman",
     "ano": 2013, "isbn": "9788582600238", "tipo": "Virtual", "exemplares": 0}
  ]
}""", language="json")
    st.caption("Também aceita uma lista simples `[ {...}, {...} ]` e nomes de campo em inglês "
               "(title, author, publisher, year, type, copies).")

if exemplo_click:
    st.session_state["entrada"] = (EXEMPLO_PDF.read_bytes(), EXEMPLO_JSON.read_bytes(),
                                   EXEMPLO_PDF.name, EXEMPLO_JSON.name)
elif processar_click and up_pdf and up_json:
    st.session_state["entrada"] = (up_pdf.getvalue(), up_json.getvalue(), up_pdf.name, up_json.name)

if "entrada" not in st.session_state:
    tela_vazia()
    st.stop()

pdf_bytes, json_bytes, nome_pdf, nome_json = st.session_state["entrada"]
chave = _hash(pdf_bytes, json_bytes)
try:
    with st.spinner("Lendo o ementário, validando referências e cruzando com o acervo…"):
        res = _processar(pdf_bytes, json_bytes, chave)
except Exception as e:  # noqa: BLE001
    st.error(f"Não foi possível processar os arquivos: {e}")
    st.stop()

if res.referencias.empty:
    st.warning("Nenhuma referência foi encontrada. Confira se o PDF tem as seções "
               "'BIBLIOGRAFIA BÁSICA' e 'BIBLIOGRAFIA COMPLEMENTAR'.")
    st.stop()

r = res.resumo
refs = res.referencias

# ------------------------------------------------------------------ painel
st.write("")
secao("2", "Painel de resultados", f"{nome_pdf} × {nome_json}")
pct_valid = 100 * r["validas"] / r["referencias"]
pct_acervo = 100 * r["obras_no_acervo"] / r["obras"] if r["obras"] else 0
st.markdown('<div class="kpis">' + "".join([
    kpi("Disciplinas", r["disciplinas"], "componentes curriculares"),
    kpi("Referências", r["referencias"], f"<b>{r['basicas']}</b> básicas · <b>{r['complementares']}</b> compl."),
    kpi("Obras distintas", r["obras"], "após agrupar repetições"),
    kpi("Formato válido", f"{pct_valid:.0f}%", f"<b>{len(res.fora_padrao)}</b> fora do padrão", pct_valid, True),
    kpi("Obras no acervo", f"{pct_acervo:.0f}%", f"<b>{len(res.nao_acervo)}</b> não encontradas", pct_acervo, True),
    kpi("Exemplares físicos", r["exemplares"], f"{r['itens_acervo']} registros no acervo"),
]) + "</div>", unsafe_allow_html=True)

aba_geral, aba_refs, aba_obras, aba_inc, aba_exp = st.tabs(
    ["Visão geral", "Referências", "Obras e frequência", "Inconsistências", "Exportar"])

# ---------- Visão geral
with aba_geral:
    g1, g2 = st.columns([1.35, 1], gap="medium")
    with g1, st.container(key="card1"):
        cabecalho_card("Obras mais adotadas", "Número de disciplinas que citam cada obra (top 12)")
        top = res.obras.head(12).copy()
        top["Obra (curta)"] = top["Obra"].where(top["Obra"].str.len() <= 56, top["Obra"].str.slice(0, 55) + "…")
        st.altair_chart(grafico_barras(top, "Obra (curta)", "Disciplinas (Qtd)", "Disciplinas",
                                       tooltip_extra=[alt.Tooltip("Tipo de Acervo:N", title="Acervo"),
                                                      alt.Tooltip("Exemplares Físicos (Qtd):Q", title="Exemplares")]),
                        width="stretch")
    with g2:
        with st.container(key="card2"):
            cabecalho_card("Situação das obras no acervo", "Quantidade de obras distintas por tipo de acervo")
            ordem = ["Físico", "Virtual", "Físico e Virtual", "Inexistente"]
            sit = (res.obras["Tipo de Acervo"].value_counts().reindex(ordem, fill_value=0)
                   .rename_axis("Situação").reset_index(name="Obras"))
            st.altair_chart(grafico_barras(sit, "Situação", "Obras", "Obras", ordenar=False),
                            width="stretch")
        with st.container(key="card3"):
            cabecalho_card("Problemas de formatação mais comuns", "Ocorrências entre as referências inválidas")
            probs = (refs["Problemas de Formatação"].str.split("; ").explode()
                     .loc[lambda s: s.fillna("") != ""]
                     .str.replace(r"\s*\(.*$", "", regex=True).str.replace(r"\s+—.*$", "", regex=True)
                     .value_counts().head(5).rename_axis("Problema").reset_index(name="Ocorrências"))
            if probs.empty:
                st.success("Nenhum problema de formatação encontrado.")
            else:
                st.altair_chart(grafico_barras(probs, "Problema", "Ocorrências", "Ocorrências", limite_rotulo=230),
                                width="stretch")

    with st.container(key="card4"):
        cabecalho_card("Disciplinas com mais pendências",
                       "Referências fora do acervo ou fora do padrão, por disciplina")
        por_disc = (refs.assign(**{
            "Fora do acervo": refs["Presente no Acervo?"].eq("Não"),
            "Fora do padrão": refs["Formato Válido?"].eq("Não"),
        }).groupby("Disciplina").agg(**{
            "Referências": ("Referência Extraída", "size"),
            "Fora do acervo": ("Fora do acervo", "sum"),
            "Fora do padrão": ("Fora do padrão", "sum"),
        }).reset_index())
        por_disc["Pendências"] = por_disc["Fora do acervo"] + por_disc["Fora do padrão"]
        por_disc = por_disc.sort_values(["Pendências", "Disciplina"], ascending=[False, True])
        st.dataframe(por_disc, hide_index=True, width="stretch", height=320,
                     column_config={"Pendências": st.column_config.ProgressColumn(
                         "Pendências", format="%d", min_value=0,
                         max_value=int(por_disc["Pendências"].max() or 1))})

# ---------- Referências
with aba_refs:
    f1, f2, f3, f4 = st.columns([2.2, 1, 1, 1.2])
    disc_sel = f1.multiselect("Disciplina", sorted(refs["Disciplina"].unique()), placeholder="Todas")
    tipo_sel = f2.selectbox("Bibliografia", ["Todas", "Básica", "Complementar"])
    form_sel = f3.selectbox("Formato válido?", ["Todos", "Sim", "Não"])
    acer_sel = f4.selectbox("No acervo?", ["Todos", "Sim", "Não"])
    busca = st.text_input("Buscar na referência", placeholder="autor, título, ISBN…")

    filtro = refs.copy()
    if disc_sel:
        filtro = filtro[filtro["Disciplina"].isin(disc_sel)]
    if tipo_sel != "Todas":
        filtro = filtro[filtro["Tipo de Bibliografia"] == tipo_sel]
    if form_sel != "Todos":
        filtro = filtro[filtro["Formato Válido?"] == form_sel]
    if acer_sel != "Todos":
        filtro = filtro[filtro["Presente no Acervo?"] == acer_sel]
    if busca:
        filtro = filtro[filtro["Referência Extraída"].str.contains(busca, case=False, regex=False)
                        | filtro["ISBN"].str.contains(busca.replace("-", ""), regex=False)]

    st.caption(f"{len(filtro)} de {len(refs)} referências")
    st.dataframe(
        filtro[COLUNAS_CSV + ["Problemas de Formatação", "Alertas", "Correspondência"]],
        hide_index=True, width="stretch", height=560,
        column_config={
            "Referência Extraída": st.column_config.TextColumn(width="large"),
            "Exemplares Físicos (Qtd)": st.column_config.NumberColumn("Exemplares", format="%d"),
            "Formato Válido?": st.column_config.TextColumn("Formato válido?", width="small"),
            "Presente no Acervo?": st.column_config.TextColumn("No acervo?", width="small"),
        })

# ---------- Obras
with aba_obras:
    st.caption("Cada obra aparece uma vez, com a frequência de citação no ementário e a disponibilidade no acervo.")
    busca_o = st.text_input("Filtrar obras", placeholder="autor ou título…", key="busca_obras")
    obras = res.obras
    if busca_o:
        obras = obras[obras["Obra"].str.contains(busca_o, case=False, regex=False)]
    st.dataframe(
        obras[["Obra", "ISBN", "Disciplinas (Qtd)", "Citações Básica", "Citações Complementar",
               "Total de Citações", "Tipo de Acervo", "Exemplares Físicos (Qtd)", "Disciplinas"]],
        hide_index=True, width="stretch", height=600,
        column_config={
            "Obra": st.column_config.TextColumn(width="large"),
            "Disciplinas (Qtd)": st.column_config.ProgressColumn(
                "Disciplinas", format="%d", min_value=0, max_value=int(res.obras["Disciplinas (Qtd)"].max())),
            "Citações Básica": st.column_config.NumberColumn("Básica", format="%d"),
            "Citações Complementar": st.column_config.NumberColumn("Complementar", format="%d"),
            "Total de Citações": st.column_config.NumberColumn("Total", format="%d"),
            "Exemplares Físicos (Qtd)": st.column_config.NumberColumn("Exemplares", format="%d"),
            "Disciplinas": st.column_config.TextColumn("Disciplinas que citam", width="large"),
        })

# ---------- Inconsistências
with aba_inc:
    i1, i2 = st.columns(2, gap="large")
    with i1:
        cabecalho_card(f"Obras fora do acervo · {len(res.nao_acervo)}", "Candidatas a aquisição, priorizadas pelas citações como bibliografia básica")
        st.dataframe(res.nao_acervo, hide_index=True, width="stretch", height=560,
                     column_config={"Referência": st.column_config.TextColumn(width="large"),
                                    "Básica": st.column_config.NumberColumn(format="%d"),
                                    "Complementar": st.column_config.NumberColumn(format="%d")})
    with i2:
        cabecalho_card(f"Referências fora do padrão · {len(res.fora_padrao)}", "Referências sem algum dos elementos mínimos exigidos")
        st.dataframe(res.fora_padrao, hide_index=True, width="stretch", height=560,
                     column_config={"Referência Extraída": st.column_config.TextColumn("Referência", width="large"),
                                    "Problemas de Formatação": st.column_config.TextColumn("Problemas", width="large"),
                                    "Tipo de Bibliografia": st.column_config.TextColumn("Tipo")})

# ---------- Exportar
with aba_exp:
    base_nome = Path(nome_pdf).stem
    e1, e2, e3 = st.columns(3, gap="medium")
    with e1:
        st.markdown('<div class="export"><div class="ico">CSV</div><h4>Planilha detalhada</h4>'
                    '<p>Uma linha por referência, com as 7 colunas exigidas mais problemas, alertas e ISBN.</p></div>',
                    unsafe_allow_html=True)
        st.download_button("Baixar planilha completa (.csv)", gerar_csv(res, completo=True),
                           f"{base_nome}_referencias.csv", "text/csv", type="primary", width="stretch")
    with e2:
        st.markdown('<div class="export"><div class="ico">CSV</div><h4>Planilha no formato do enunciado</h4>'
                    '<p>Somente as colunas: Disciplina, Tipo, Referência, Formato, Acervo, Tipo de acervo, Exemplares.</p></div>',
                    unsafe_allow_html=True)
        st.download_button("Baixar planilha simples (.csv)", gerar_csv(res, completo=False),
                           f"{base_nome}_referencias_simples.csv", "text/csv", width="stretch")
    with e3:
        st.markdown('<div class="export"><div class="ico">PDF</div><h4>Relatório gerencial</h4>'
                    '<p>Frequência de citação, disponibilidade e listas de inconsistências e pendências.</p></div>',
                    unsafe_allow_html=True)
        with st.spinner("Gerando relatório…"):
            pdf_rel = _pdf(res, chave, nome_pdf, nome_json)
        st.download_button("Baixar relatório (.pdf)", pdf_rel, f"{base_nome}_relatorio.pdf",
                           "application/pdf", type="primary", width="stretch")

st.markdown('<div class="rodape">Sistema de Auditoria e Análise de Bibliografia de PPCs · '
            'feito em <b>Python</b> com Streamlit, pdfplumber, rapidfuzz e reportlab</div>',
            unsafe_allow_html=True)
