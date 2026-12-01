"""Sistema de Auditoria e Análise de Bibliografia de PPCs — interface web (Streamlit).

Executar:  streamlit run app.py
"""
from __future__ import annotations

import hashlib
import html
import json
from pathlib import Path

import importlib
import sys
import time

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import core


MODULOS_CORE = ("core.texto", "core.parser_pdf", "core.validador", "core.acervo",
                "core.analise", "core.relatorio_pdf")


def _recarregar_core_se_mudou():
    """O Streamlit Cloud relê o app.py a cada atualização do repositório, mas pode manter na memória
    a versão antiga dos módulos de core/. Recarrega (na ordem das dependências) os módulos cujo
    arquivo é mais novo que o momento em que foram carregados."""
    recarregar = False
    for nome in MODULOS_CORE:
        modulo = sys.modules.get(nome)
        if modulo is None:
            continue
        arquivo = Path(modulo.__file__)
        carregado = getattr(modulo, "_carregado_em", 0)   # versões antigas não têm a marca
        if recarregar or not carregado or arquivo.stat().st_mtime > carregado:
            importlib.reload(modulo)
            modulo._carregado_em = time.time()
            recarregar = True                              # dependentes também precisam recarregar


def _marcar_core_carregado():
    for nome in MODULOS_CORE:
        modulo = sys.modules.get(nome)
        if modulo is not None and not getattr(modulo, "_carregado_em", 0):
            modulo._carregado_em = time.time()


_recarregar_core_se_mudou()

from core.acervo import carregar_acervo
from core.analise import COLUNAS_CSV, VERSAO_DADOS, Resultado, gerar_csv, processar
from core.relatorio_pdf import gerar_pdf
from core.texto import isbn_para_13, normalizar

_marcar_core_carregado()

RAIZ = Path(__file__).parent
EXEMPLO_PDF = RAIZ / "dados_exemplo" / "ementario_engenharia_mecanica.pdf"
EXEMPLO_JSON = RAIZ / "dados_exemplo" / "acervo.json"

LARANJA = "#F28C28"
CHUMBO_GRID = "#3A3F44"
TEXTO_EIXO = "#AEB4BA"

PAGINAS = {
    "arquivos": ":material/upload_file: Arquivos",
    "painel": ":material/dashboard: Painel",
    "referencias": ":material/format_list_bulleted: Referências",
    "obras": ":material/menu_book: Obras",
    "fora_acervo": ":material/remove_shopping_cart: Fora do acervo",
    "fora_padrao": ":material/rule: Fora do padrão",
    "exportar": ":material/download: Exportar",
}

st.set_page_config(page_title="Auditoria de Bibliografia · PPC", page_icon="📚", layout="wide")
st.markdown(f"<style>{(RAIZ / 'assets' / 'style.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


# ------------------------------------------------------------------ processamento
@st.cache_data(show_spinner=False, max_entries=8)
def _processar(pdf_bytes: bytes, json_bytes: bytes, _chave: str, versao: str = VERSAO_DADOS) -> Resultado:
    return processar(pdf_bytes, carregar_acervo(json_bytes))


@st.cache_data(show_spinner=False, max_entries=8)
def _pdf(_res: Resultado, chave: str, nome_pdf: str, nome_json: str, versao: str = VERSAO_DADOS) -> bytes:
    return gerar_pdf(_res, nome_pdf, nome_json)


def _hash(*partes: bytes) -> str:
    h = hashlib.sha1()
    for p in partes:
        h.update(p)
    return h.hexdigest()


def filtrar_texto(df: pd.DataFrame, busca: str, colunas: list[str]) -> pd.DataFrame:
    """Pesquisa sem diferenciar acentos/maiúsculas. Todas as palavras digitadas precisam aparecer
    (em qualquer ordem) em alguma das colunas. ISBN pode ser digitado com ou sem hífens."""
    termos = normalizar(busca.replace("-", "")).split()
    if not termos:
        return df
    alvo = df[colunas].astype(str).agg(" ".join, axis=1).map(lambda t: normalizar(t.replace("-", "")))
    mascara = pd.Series(True, index=df.index)
    for t in termos:
        mascara &= alvo.str.contains(t, regex=False)
    return df[mascara]


# ------------------------------------------------------------------ componentes visuais
def kpi(rotulo: str, valor, det: str = "", pct: float | None = None, destaque=False) -> str:
    barra = f'<div class="barra"><i style="width:{max(0, min(100, pct)):.0f}%"></i></div>' if pct is not None else ""
    return (f'<div class="kpi{" destaque" if destaque else ""}"><div class="rotulo">{rotulo}</div>'
            f'<div class="valor">{valor}</div><div class="det">{det}</div>{barra}</div>')


def cabecalho(titulo: str, desc: str = ""):
    st.markdown(f'<div class="pag-h"><h2>{titulo}</h2><p>{desc}</p></div>', unsafe_allow_html=True)


def cabecalho_card(titulo: str, desc: str = ""):
    st.markdown(f'<div class="card-h"><h4>{titulo}</h4><div class="desc">{desc}</div></div>', unsafe_allow_html=True)


def dica_clique():
    st.markdown('<div class="dica">Clique em uma linha para abrir a ficha da obra, com a capa e os dados do acervo.</div>',
                unsafe_allow_html=True)


def grafico_barras(df: pd.DataFrame, cat: str, val: str, titulo_val: str, limite_rotulo: int = 330,
                   tooltip_extra: list | None = None, ordenar=True):
    y = alt.Y(f"{cat}:N", sort="-x" if ordenar else None, title=None,
              axis=alt.Axis(labelLimit=limite_rotulo, labelColor=TEXTO_EIXO, labelFontSize=11.5, ticks=False,
                            domain=False, labelOverlap=False, labelPadding=8))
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


# ------------------------------------------------------------------ ficha da obra (capa)
def _isbn10(isbn13: str) -> str:
    if len(isbn13) != 13 or not isbn13.startswith("978"):
        return ""
    base = isbn13[3:12]
    soma = sum((10 - i) * int(c) for i, c in enumerate(base))
    dv = (11 - soma % 11) % 11
    return base + ("X" if dv == 10 else str(dv))


def urls_capa(isbns: list[str], capas_acervo: list[str]) -> list[str]:
    """Ordem de tentativa: capa cadastrada no acervo -> Open Library -> Minha Biblioteca -> Google Livros."""
    urls = [c for c in capas_acervo if c.startswith("http")]
    vistos = []
    for i in isbns:
        i13 = isbn_para_13(i)
        if len(i13) == 13 and i13 not in vistos:
            vistos.append(i13)
    for i13 in vistos:
        urls.append(f"https://covers.openlibrary.org/b/isbn/{i13}-L.jpg?default=false")
        i10 = _isbn10(i13)
        if i10:
            urls.append(f"https://covers.openlibrary.org/b/isbn/{i10}-L.jpg?default=false")
    for i13 in vistos:
        urls.append(f"https://covers.vitalbook.com/vbid/{i13}/width/480")
    for i13 in vistos:
        urls.append(f"https://books.google.com/books/content?vid=ISBN{i13}&printsec=frontcover&img=1&zoom=1")
    return list(dict.fromkeys(urls))


def mostrar_capa(urls: list[str]):
    """Mostra a primeira capa que carregar; se nenhuma carregar, mostra um aviso."""
    componente = f"""
    <html><body style="margin:0;background:transparent;font-family:Inter,system-ui,sans-serif">
    <div style="width:100%;height:330px;display:flex;align-items:center;justify-content:center;
                background:#24282C;border:1px solid #3A3F44;border-radius:12px;overflow:hidden">
      <img id="capa" alt="Capa do livro" style="max-width:100%;max-height:326px;display:none;
           box-shadow:0 6px 24px rgba(0,0,0,.45)">
      <div id="sem" style="display:none;color:#8A9199;text-align:center;font-size:13px;padding:16px">
        <div style="font-size:34px;color:#F28C28;margin-bottom:8px">&#128213;</div>
        Capa não encontrada<br><span style="font-size:11px">confira pelos dados ao lado</span></div>
      <div id="car" style="color:#8A9199;font-size:12px">carregando capa…</div>
    </div>
    <script>
      const urls = {json.dumps(urls)};
      const img = document.getElementById('capa'); let i = -1;
      function proxima() {{
        i++;
        if (i >= urls.length) {{
          img.style.display = 'none'; document.getElementById('car').style.display = 'none';
          document.getElementById('sem').style.display = 'block'; return;
        }}
        img.src = urls[i];
      }}
      img.onerror = proxima;
      img.onload = () => {{
        if (img.naturalWidth < 60 || img.naturalHeight < 60) {{ proxima(); return; }}
        img.style.display = 'block'; document.getElementById('car').style.display = 'none';
      }};
      proxima();
    </script></body></html>"""
    components.html(componente, height=336)


@st.dialog("Ficha da obra", width="large")
def ficha(res: Resultado, ids: list[int]):
    refs = res.referencias.set_index("ID")
    ids = [i for i in ids if i in refs.index]
    if not ids:
        st.info("Referência não encontrada.")
        return
    principal = res.detalhes[ids[0]]
    itens, vistos = [], set()
    for i in ids:
        for it in res.detalhes[i]["itens"]:
            chave = (it["titulo"], it["tipo"], it["isbn13"], it["localizacao"], it["ano"])
            if chave not in vistos:
                vistos.add(chave)
                itens.append(it)
    isbns = [res.detalhes[i]["campos"]["ISBN"] for i in ids] + [it["isbn13"] for it in itens]
    isbns = [i for i in isbns if i]
    capas = [it["capa"] for it in itens if it.get("capa")]

    c1, c2 = st.columns([1, 1.7], gap="medium")
    with c1:
        mostrar_capa(urls_capa(isbns, capas))
        if isbns:
            i13 = isbn_para_13(isbns[0])
            st.markdown(f'<div class="links-capa">ISBN <b>{html.escape(i13)}</b><br>'
                        f'<a href="https://www.google.com/search?tbm=bks&q=isbn:{i13}" target="_blank">Google Livros</a> · '
                        f'<a href="https://openlibrary.org/isbn/{i13}" target="_blank">Open Library</a></div>',
                        unsafe_allow_html=True)
    with c2:
        campos = principal["campos"]
        st.markdown(f'<div class="ficha-titulo">{html.escape(campos["Título"] or "(título não identificado)")}</div>'
                    f'<div class="ficha-autor">{html.escape(campos["Autor(es)"] or "Autor não identificado")}</div>',
                    unsafe_allow_html=True)
        disciplinas = refs.loc[ids, ["Disciplina", "Tipo de Bibliografia"]].drop_duplicates()
        chips = "".join(f'<span class="chip-d">{html.escape(d)} <i>{html.escape(t)}</i></span>'
                        for d, t in disciplinas.itertuples(index=False))
        st.markdown(f'<div class="ficha-sec">Citada em {disciplinas["Disciplina"].nunique()} disciplina(s)</div>'
                    f'<div class="chips-d">{chips}</div>', unsafe_allow_html=True)

        st.markdown('<div class="ficha-sec">No acervo da biblioteca</div>', unsafe_allow_html=True)
        if not itens:
            st.markdown('<div class="status nao">Não encontrada no acervo — candidata a aquisição</div>',
                        unsafe_allow_html=True)
        else:
            fisicos = sum(it["exemplares"] for it in itens if it["tipo"] == "Físico")
            tipos = sorted({it["tipo"] for it in itens})
            st.markdown(f'<div class="status sim">Encontrada · {" e ".join(tipos)} · '
                        f'{fisicos} exemplar(es) físico(s)</div>', unsafe_allow_html=True)
            linhas = "".join(
                f'<tr><td><b>{html.escape(it["tipo"])}</b></td><td>{html.escape(it["titulo"])}'
                f'<br><span>{html.escape(it["autor"])}</span></td>'
                f'<td>{html.escape(str(it["ano"] or "—"))}</td>'
                f'<td>{it["exemplares"] if it["tipo"] == "Físico" else "—"}</td>'
                f'<td>{html.escape(it["localizacao"] or "—")}</td></tr>' for it in itens[:8])
            st.markdown('<table class="t-acervo"><tr><th>Tipo</th><th>Registro no acervo</th><th>Ano</th>'
                        f'<th>Exempl.</th><th>Localização</th></tr>{linhas}</table>', unsafe_allow_html=True)

    st.markdown('<div class="ficha-sec">Referência no ementário</div>', unsafe_allow_html=True)
    textos = refs.loc[ids, "Referência Extraída"].drop_duplicates().tolist()
    for t in textos[:4]:
        st.markdown(f'<div class="ref-box">{html.escape(t)}</div>', unsafe_allow_html=True)
    if len(textos) > 4:
        st.caption(f"+ {len(textos) - 4} variações da mesma referência")

    st.markdown('<div class="ficha-sec">Conferência do formato (ABNT)</div>', unsafe_allow_html=True)
    opcionais = {"Edição", "Volume", "ISBN"}
    celulas = ""
    for nome, valor in campos.items():
        if valor:
            classe, marca = "ok", "✓"
        elif nome in opcionais:
            classe, marca = "op", "–"
        else:
            classe, marca = "falta", "✗"
        celulas += (f'<div class="campo {classe}"><span>{marca} {nome}</span>'
                    f'<b>{html.escape(str(valor) or ("não se aplica" if nome in opcionais else "ausente"))}</b></div>')
    st.markdown(f'<div class="campos">{celulas}</div>', unsafe_allow_html=True)
    for p in principal["problemas"]:
        st.markdown(f'<div class="msg erro">✗ {html.escape(p)}</div>', unsafe_allow_html=True)
    for a in principal["alertas"]:
        st.markdown(f'<div class="msg alerta">! {html.escape(a)}</div>', unsafe_allow_html=True)
    if not principal["problemas"]:
        st.markdown('<div class="msg certo">✓ Referência atende aos requisitos mínimos</div>', unsafe_allow_html=True)


def ids_da_obra(res: Resultado, id_ref: int) -> list[int]:
    """Referência clicada primeiro, seguida das outras citações da mesma obra."""
    refs = res.referencias
    obra = refs.loc[refs["ID"] == id_ref, "ID Obra"]
    if obra.empty:
        return [id_ref]
    outros = refs.loc[(refs["ID Obra"] == obra.iloc[0]) & (refs["ID"] != id_ref), "ID"].tolist()
    return [id_ref] + [int(i) for i in outros]


def tabela_clicavel(df: pd.DataFrame, chave: str, ids_da_linha, res: Resultado, **kwargs):
    """Tabela com seleção de linha; ao selecionar uma linha nova, abre a ficha."""
    evento = st.dataframe(df, key=chave, on_select="rerun", selection_mode="single-row",
                          hide_index=True, width="stretch", **kwargs)
    linhas = evento.selection.rows if evento and evento.selection else []
    atual = None
    if linhas and linhas[0] < len(df):
        atual = ids_da_linha(df.iloc[linhas[0]])
    marcador = f"_aberto_{chave}"
    if atual != st.session_state.get(marcador):
        st.session_state[marcador] = atual
        if atual:
            ficha(res, atual)


# ------------------------------------------------------------------ cabeçalho
st.markdown("""
<div class="hero">
  <div class="eyebrow">Biblioteca Universitária · Auditoria de PPC</div>
  <h1>Análise de <em class="laranja">Bibliografia</em> dos Projetos Pedagógicos</h1>
  <p>Leia o ementário do curso, valide o padrão das referências e descubra o que já existe no acervo
     físico e virtual, e o que falta adquirir.</p>
</div>""", unsafe_allow_html=True)

if "pagina" not in st.session_state:
    st.session_state["pagina"] = "arquivos"
if st.session_state.get("_ir_para"):
    st.session_state["pagina"] = st.session_state.pop("_ir_para")

pagina = st.segmented_control("Navegação", list(PAGINAS), format_func=PAGINAS.get, key="pagina",
                              label_visibility="collapsed", width="stretch")
if pagina is None:  # clique na aba já selecionada desmarca o controle: mantém a página anterior
    pagina = st.session_state.get("_ultima", "arquivos")
st.session_state["_ultima"] = pagina

entrada = st.session_state.get("entrada")
res: Resultado | None = None
if entrada:
    pdf_bytes, json_bytes, nome_pdf, nome_json = entrada
    chave = _hash(pdf_bytes, json_bytes)
    try:
        with st.spinner("Lendo o ementário, validando referências e cruzando com o acervo…"):
            res = _processar(pdf_bytes, json_bytes, chave, VERSAO_DADOS)
            if "ID" not in res.referencias.columns or "IDs" not in res.obras.columns:
                # Resultado antigo vindo do cache de uma versão anterior do app: refaz o processamento
                _processar.clear()
                res = _processar(pdf_bytes, json_bytes, chave, VERSAO_DADOS)
    except Exception as e:  # noqa: BLE001
        st.error(f"Não foi possível processar os arquivos: {e}")
        st.session_state.pop("entrada", None)
        res = None


def precisa_dos_arquivos():
    st.markdown('<div class="vazio"><div class="grande">Nenhum ementário processado ainda</div>'
                'Vá até a aba <b>Arquivos</b>, envie o ementário (PDF) e o acervo (JSON), ou use os arquivos de exemplo.'
                '</div>', unsafe_allow_html=True)
    if st.button("Ir para Arquivos", type="primary"):
        st.session_state["_ir_para"] = "arquivos"
        st.rerun()


# ================================================================== ARQUIVOS
if pagina == "arquivos":
    cabecalho("Arquivos de entrada", "Envie o ementário do curso e a base do acervo da biblioteca.")
    c1, c2 = st.columns(2, gap="medium")
    with c1:
        up_pdf = st.file_uploader("Ementário (PDF)", type=["pdf"], key="pdf",
                                  help="PDF com as disciplinas, ementas e bibliografias básica e complementar.")
    with c2:
        up_json = st.file_uploader("Base do acervo (JSON)", type=["json"], key="json",
                                   help="Exportação do acervo com título, autor, editora, ano, ISBN, tipo e exemplares.")
    b1, b2, _ = st.columns([1.1, 1.3, 3])
    processar_click = b1.button("Processar arquivos", type="primary", width="stretch",
                                disabled=not (up_pdf and up_json))
    exemplo_click = b2.button("Usar arquivos de exemplo", width="stretch")

    if exemplo_click or (processar_click and up_pdf and up_json):
        if exemplo_click:
            st.session_state["entrada"] = (EXEMPLO_PDF.read_bytes(), EXEMPLO_JSON.read_bytes(),
                                           EXEMPLO_PDF.name, EXEMPLO_JSON.name)
        else:
            st.session_state["entrada"] = (up_pdf.getvalue(), up_json.getvalue(), up_pdf.name, up_json.name)
        p, j, _, _ = st.session_state["entrada"]
        with st.spinner("Lendo o ementário, validando referências e cruzando com o acervo…"):
            try:
                _processar(p, j, _hash(p, j), VERSAO_DADOS)
            except Exception as e:  # noqa: BLE001
                st.error(f"Não foi possível processar os arquivos: {e}")
                st.session_state.pop("entrada", None)
                st.stop()
        st.session_state["_ir_para"] = "painel"
        st.rerun()

    if res is not None:
        st.success(f"Processado: **{entrada[2]}** × **{entrada[3]}** — {res.resumo['referencias']} referências "
                   f"em {res.resumo['disciplinas']} disciplinas. Use as abas acima para navegar pelos resultados.")

    with st.expander("Formato esperado do JSON do acervo"):
        st.code("""[
  {
    "TIPO_ACERVO": "FÍSICO",
    "TÍTULO": "Tubulações industriais:",
    "SUBTÍTULO": "materiais, projeto e desenho",
    "AUTOR (A)": "TELLES, Pedro Carlos da Silva.",
    "EDITORA/SELO": "Rio de Janeiro: LTC, 1982.",
    "ISBN": "ISBN 8521601794.",
    "IMAGEM DA CAPA": "",
    "LOCALIZACAO": "621.643 T274t",
    "EXEMPLARES": "1"
  }
]""", language="json")
        st.caption("Também aceita nomes de campo simples (titulo, autor, editora, ano, isbn, tipo, exemplares) "
                   "ou em inglês (title, author, publisher, year, type, copies).")

elif res is None:
    precisa_dos_arquivos()

# ================================================================== PAINEL
elif pagina == "painel":
    r = res.resumo
    refs = res.referencias
    cabecalho("Painel de resultados", f"{entrada[2]} × {entrada[3]}")
    pct_valid = 100 * r["validas"] / r["referencias"]
    pct_acervo = 100 * r["obras_no_acervo"] / r["obras"] if r["obras"] else 0
    st.markdown('<div class="kpis">' + "".join([
        kpi("Disciplinas", r["disciplinas"], "componentes curriculares"),
        kpi("Referências", r["referencias"], f"<b>{r['basicas']}</b> básicas · <b>{r['complementares']}</b> compl."),
        kpi("Obras distintas", r["obras"], "após agrupar repetições"),
        kpi("Formato válido", f"{pct_valid:.0f}%", f"<b>{len(res.fora_padrao)}</b> fora do padrão", pct_valid, True),
        kpi("Obras no acervo", f"{pct_acervo:.0f}%", f"<b>{len(res.nao_acervo)}</b> não encontradas", pct_acervo, True),
        kpi("Exemplares físicos", f"{r['exemplares']:,}".replace(",", "."),
            f"{r['itens_acervo']:,} registros no acervo".replace(",", ".")),
    ]) + "</div>", unsafe_allow_html=True)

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
            st.altair_chart(grafico_barras(sit, "Situação", "Obras", "Obras", ordenar=False), width="stretch")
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
        cabecalho_card("Disciplinas com mais pendências", "Referências fora do acervo ou fora do padrão, por disciplina")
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

# ================================================================== REFERÊNCIAS
elif pagina == "referencias":
    refs = res.referencias
    cabecalho("Referências do ementário", "Todas as referências extraídas, uma por linha, com a validação e o acervo.")
    busca = st.text_input("Pesquisar", placeholder="Digite autor, título, disciplina ou ISBN e pressione Enter "
                                                   "(acentos e maiúsculas não importam)", key="busca_refs")
    f1, f2, f3, f4 = st.columns([2.2, 1, 1, 1.2])
    disc_sel = f1.multiselect("Disciplina", sorted(refs["Disciplina"].unique()), placeholder="Todas")
    tipo_sel = f2.selectbox("Bibliografia", ["Todas", "Básica", "Complementar"])
    form_sel = f3.selectbox("Formato válido?", ["Todos", "Sim", "Não"])
    acer_sel = f4.selectbox("No acervo?", ["Todos", "Sim", "Não"])

    filtro = refs
    if disc_sel:
        filtro = filtro[filtro["Disciplina"].isin(disc_sel)]
    if tipo_sel != "Todas":
        filtro = filtro[filtro["Tipo de Bibliografia"] == tipo_sel]
    if form_sel != "Todos":
        filtro = filtro[filtro["Formato Válido?"] == form_sel]
    if acer_sel != "Todos":
        filtro = filtro[filtro["Presente no Acervo?"] == acer_sel]
    filtro = filtrar_texto(filtro, busca, ["Disciplina", "Referência Extraída", "ISBN"])

    st.caption(f"{len(filtro)} de {len(refs)} referências")
    dica_clique()
    tabela_clicavel(
        filtro[["ID"] + COLUNAS_CSV], "t_refs", lambda row: ids_da_obra(res, int(row["ID"])), res, height=560,
        column_order=COLUNAS_CSV,
        column_config={
            "Referência Extraída": st.column_config.TextColumn(width="large"),
            "Exemplares Físicos (Qtd)": st.column_config.NumberColumn("Exemplares", format="%d"),
            "Formato Válido?": st.column_config.TextColumn("Formato válido?", width="small"),
            "Presente no Acervo?": st.column_config.TextColumn("No acervo?", width="small"),
        })

# ================================================================== OBRAS
elif pagina == "obras":
    obras = res.obras
    cabecalho("Obras e frequência de citação",
              "Cada obra aparece uma vez, com quantas disciplinas a utilizam e a disponibilidade no acervo.")
    o1, o2 = st.columns([3, 1.2])
    busca = o1.text_input("Pesquisar", placeholder="Autor, título, disciplina ou ISBN e pressione Enter",
                          key="busca_obras")
    tipo_ac = o2.selectbox("Situação no acervo", ["Todas", "Físico", "Virtual", "Físico e Virtual", "Inexistente"])
    filtro = obras if tipo_ac == "Todas" else obras[obras["Tipo de Acervo"] == tipo_ac]
    filtro = filtrar_texto(filtro, busca, ["Obra", "ISBN", "Disciplinas", "Referência"])
    st.caption(f"{len(filtro)} de {len(obras)} obras")
    dica_clique()
    colunas = ["Obra", "ISBN", "Disciplinas (Qtd)", "Citações Básica", "Citações Complementar",
               "Total de Citações", "Tipo de Acervo", "Exemplares Físicos (Qtd)", "Disciplinas"]
    tabela_clicavel(
        filtro[["IDs"] + colunas], "t_obras", lambda row: [int(i) for i in row["IDs"]], res, height=600,
        column_order=colunas,
        column_config={
            "Obra": st.column_config.TextColumn(width="large"),
            "Disciplinas (Qtd)": st.column_config.ProgressColumn(
                "Disciplinas", format="%d", min_value=0, max_value=int(obras["Disciplinas (Qtd)"].max())),
            "Citações Básica": st.column_config.NumberColumn("Básica", format="%d"),
            "Citações Complementar": st.column_config.NumberColumn("Complementar", format="%d"),
            "Total de Citações": st.column_config.NumberColumn("Total", format="%d"),
            "Exemplares Físicos (Qtd)": st.column_config.NumberColumn("Exemplares", format="%d"),
            "Disciplinas": st.column_config.TextColumn("Disciplinas que citam", width="large"),
        })

# ================================================================== FORA DO ACERVO
elif pagina == "fora_acervo":
    na = res.nao_acervo
    cabecalho(f"Obras fora do acervo · {len(na)}",
              "Candidatas a aquisição, priorizadas pela quantidade de citações como bibliografia básica.")
    busca = st.text_input("Pesquisar", placeholder="Autor, título ou disciplina e pressione Enter", key="busca_na")
    filtro = filtrar_texto(na, busca, ["Referência", "Disciplinas"])
    st.caption(f"{len(filtro)} de {len(na)} obras")
    dica_clique()
    ids_obra = res.obras.set_index("ID Obra")["IDs"].to_dict()
    tabela_clicavel(
        filtro, "t_na", lambda row: [int(i) for i in ids_obra.get(row["ID Obra"], [row["ID"]])], res, height=600,
        column_order=["Referência", "Disciplinas", "Básica", "Complementar"],
        column_config={"Referência": st.column_config.TextColumn(width="large"),
                       "Disciplinas": st.column_config.TextColumn(width="medium"),
                       "Básica": st.column_config.NumberColumn(format="%d"),
                       "Complementar": st.column_config.NumberColumn(format="%d")})

# ================================================================== FORA DO PADRÃO
elif pagina == "fora_padrao":
    fp = res.fora_padrao
    cabecalho(f"Referências fora do padrão · {len(fp)}",
              "Referências sem algum dos elementos mínimos: autor, título, local, editora e ano (ABNT).")
    p1, p2 = st.columns([2, 1.5])
    busca = p1.text_input("Pesquisar", placeholder="Autor, título ou disciplina e pressione Enter", key="busca_fp")
    tipos_prob = sorted({p.split(" (")[0].split(" —")[0] for ps in fp["Problemas de Formatação"]
                         for p in ps.split("; ") if p})
    prob_sel = p2.selectbox("Tipo de problema", ["Todos"] + tipos_prob)
    filtro = fp
    if prob_sel != "Todos":
        filtro = filtro[filtro["Problemas de Formatação"].str.contains(prob_sel, regex=False)]
    filtro = filtrar_texto(filtro, busca, ["Disciplina", "Referência Extraída"])
    st.caption(f"{len(filtro)} de {len(fp)} referências")
    dica_clique()
    tabela_clicavel(
        filtro, "t_fp", lambda row: ids_da_obra(res, int(row["ID"])), res, height=600,
        column_order=["Disciplina", "Tipo de Bibliografia", "Referência Extraída", "Problemas de Formatação"],
        column_config={"Referência Extraída": st.column_config.TextColumn("Referência", width="large"),
                       "Problemas de Formatação": st.column_config.TextColumn("Problemas", width="large"),
                       "Tipo de Bibliografia": st.column_config.TextColumn("Tipo")})

# ================================================================== EXPORTAR
elif pagina == "exportar":
    pdf_bytes, json_bytes, nome_pdf, nome_json = entrada
    cabecalho("Exportar resultados", "Baixe a planilha detalhada e o relatório gerencial.")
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
            pdf_rel = _pdf(res, _hash(pdf_bytes, json_bytes), nome_pdf, nome_json, VERSAO_DADOS)
        st.download_button("Baixar relatório (.pdf)", pdf_rel, f"{base_nome}_relatorio.pdf",
                           "application/pdf", type="primary", width="stretch")

st.markdown('<div class="rodape">Sistema de Auditoria e Análise de Bibliografia de PPCs · '
            'feito em <b>Python</b> com Streamlit, pdfplumber, rapidfuzz e reportlab</div>',
            unsafe_allow_html=True)
