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
from datetime import datetime

import altair as alt
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import core


MODULOS_CORE = ("core.texto", "core.parser_pdf", "core.validador", "core.acervo",
                "core.analise", "core.relatorio_pdf", "core.historico")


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
from core.analise import COLUNAS_CSV, SITUACOES, VERSAO_DADOS, Resultado, consolidar, gerar_csv, processar
from core.relatorio_pdf import gerar_pdf
from core.texto import isbn_para_13, normalizar
from core import historico

_marcar_core_carregado()

RAIZ = Path(__file__).parent
EXEMPLO_PDF = RAIZ / "dados_exemplo" / "ementario_engenharia_mecanica.pdf"
EXEMPLO_JSON = RAIZ / "dados_exemplo" / "acervo.json"

LARANJA = "#F28C28"
CHUMBO_GRID = "#3A3F44"
TEXTO_EIXO = "#AEB4BA"

PAGINAS = {
    "arquivos": "Arquivos",
    "historico": "Histórico",
    "painel": "Painel",
    "disciplinas": "Disciplinas",
    "referencias": "Referências",
    "obras": "Obras",
    "confirmar": "A confirmar",
    "fora_acervo": "Fora do acervo",
    "fora_padrao": "Fora do padrão",
    "consultar": "Acervo",
    "qualidade": "Qualidade",
    "exportar": "Exportar",
}

st.set_page_config(page_title="Auditoria de Bibliografia · PPC", page_icon="📚", layout="wide",
                   initial_sidebar_state="auto")  # aberto no computador, recolhido (☰) no celular
st.markdown(f"<style>{(RAIZ / 'assets' / 'style.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


# ------------------------------------------------------------------ processamento
@st.cache_data(show_spinner=False, max_entries=8)
def _processar(pdf_bytes: bytes, json_bytes: bytes, _chave: str, versao: str = VERSAO_DADOS) -> Resultado:
    return processar(pdf_bytes, carregar_acervo(json_bytes))


@st.cache_data(show_spinner=False, max_entries=8)
def _pdf(_res: Resultado, chave: str, nome_pdf: str, nome_json: str, versao: str = VERSAO_DADOS,
         conferencias: str = "") -> bytes:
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
        situacao = refs.loc[ids[0], "Situação"]
        conferido = refs.loc[ids[0], "Conferência"]
        cor = {"Encontrado": "sim", "A confirmar": "conf", "Não encontrado": "nao"}[situacao]
        st.markdown(f'<div class="sit {cor}">{situacao}{" · conferido" if conferido else ""}</div>',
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

    if itens:
        painel_conferencia(int(refs.loc[ids[0], "ID Obra"]), situacao, conferido)

    st.markdown('<div class="ficha-sec">Referência no ementário</div>', unsafe_allow_html=True)
    textos = refs.loc[ids, "Referência Extraída"].drop_duplicates().tolist()
    for t in textos[:4]:
        st.markdown(f'<div class="ref-box">{html.escape(t)}</div>', unsafe_allow_html=True)
    if len(textos) > 4:
        st.caption(f"+ {len(textos) - 4} variações da mesma referência")

    isbn_citado = isbn_para_13(campos["ISBN"]) if campos["ISBN"] else ""
    mesma_edicao = [it for it in itens if isbn_citado and it["isbn13"] == isbn_citado]
    if isbn_citado and itens and not mesma_edicao:
        st.markdown(f'<div class="msg alerta">! A edição citada no ementário (ISBN {html.escape(isbn_citado)}) '
                    'não está no acervo — os registros acima são de outra(s) edição(ões) da mesma obra.</div>',
                    unsafe_allow_html=True)
    fonte = mesma_edicao or ([] if isbn_citado else itens)
    abnt_acervo = next((it.get("abnt") for it in fonte if it.get("abnt")), "")
    abnt_outra = "" if abnt_acervo else next((it.get("abnt") for it in itens if it.get("abnt")), "")
    if abnt_acervo:
        rotulo = ("Como a obra está cadastrada no acervo (modelo para corrigir o ementário)"
                  if principal["problemas"] else "Como a obra está cadastrada no acervo")
        st.markdown(f'<div class="ficha-sec">{rotulo}</div><div class="ref-box acervo">{html.escape(abnt_acervo)}</div>',
                    unsafe_allow_html=True)
    elif abnt_outra:
        st.markdown('<div class="ficha-sec">Cadastro de outra edição no acervo (só como modelo de formatação)</div>'
                    f'<div class="ref-box acervo">{html.escape(abnt_outra)}</div>', unsafe_allow_html=True)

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


def painel_conferencia(id_obra: int, situacao: str, conferido: str):
    """Conferência humana: confirma (ou não) se o registro achado no acervo é mesmo a obra citada."""
    chave = st.session_state.get("_chave_atual", "")
    confs = historico.conferencias(chave)
    atual = confs.get(id_obra, {})
    with st.container(key=f"card_conf_{id_obra}"):
        st.markdown('<div class="card-h"><h4>Conferência</h4><div class="desc">'
                    + ("Achada só por título e autor: confira capa, edição e ano e confirme se é a mesma obra."
                       if situacao == "A confirmar" and not conferido else
                       "Altere se o cruzamento automático estiver errado.") + '</div></div>', unsafe_allow_html=True)
        k1, k2 = st.columns([1.4, 2])
        escolha = k1.radio("Resultado da conferência", SITUACOES, horizontal=True, key=f"conf_s_{id_obra}",
                           index=SITUACOES.index(atual.get("status", situacao)))
        obs = k2.text_input("Observação", value=atual.get("obs", ""), key=f"conf_o_{id_obra}",
                            placeholder="Ex.: edição diferente, mas serve; é outro livro do mesmo autor…")
        b1, b2, _ = st.columns([1, 1, 2])
        if b1.button("Salvar conferência", type="primary", key=f"conf_b_{id_obra}", width="stretch"):
            confs[id_obra] = {"status": escolha, "obs": obs.strip(), "em": historico.agora()}
            historico.salvar_conferencias(chave, confs)
            st.session_state["_nao_abrir_ficha"] = True
            st.toast(f"Conferência salva: {escolha}")
            st.rerun()
        if atual and b2.button("Desfazer", key=f"conf_d_{id_obra}", width="stretch"):
            confs.pop(id_obra, None)
            historico.salvar_conferencias(chave, confs)
            st.session_state["_nao_abrir_ficha"] = True
            st.rerun()


def tabela_clicavel(df: pd.DataFrame, chave: str, ids_da_linha, res: Resultado, **kwargs):
    """Tabela com seleção de linha; ao selecionar uma linha nova, abre a ficha."""
    evento = st.dataframe(df, key=chave, on_select="rerun", selection_mode="single-row",
                          hide_index=True, width="stretch", **kwargs)
    linhas = evento.selection.rows if evento and evento.selection else []
    atual = None
    if linhas and linhas[0] < len(df):
        atual = ids_da_linha(df.iloc[linhas[0]])
    marcador = f"_aberto_{chave}"
    if st.session_state.pop("_nao_abrir_ficha", False):
        # acabou de salvar uma conferência: a lista mudou e a linha selecionada pode ser outra obra
        st.session_state[marcador] = atual
        return
    if atual != st.session_state.get(marcador):
        st.session_state[marcador] = atual
        if atual:
            ficha(res, atual)


# ------------------------------------------------------------------ catálogo do acervo
@st.cache_data(show_spinner=False, max_entries=4)
def _catalogo(json_bytes: bytes, _chave: str, versao: str = VERSAO_DADOS) -> pd.DataFrame:
    """Acervo inteiro como tabela, com texto de busca normalizado e uma chave que agrupa os
    registros da mesma obra (mesmo título + mesmo sobrenome do 1º autor)."""
    itens = carregar_acervo(json_bytes)
    df = pd.DataFrame([{
        "Título": it.titulo, "Autor": it.autor, "Editora": it.editora, "Ano": it.ano, "ISBN": it.isbn13,
        "Tipo": it.tipo, "Exemplares": it.exemplares, "Localização": it.localizacao, "Capa": it.capa,
        "ABNT": it.abnt, "Problemas": "; ".join(it.problemas),
        "_obra": f"{normalizar(it.titulo)}|{it.sobrenome}",   # volumes diferentes = obras diferentes
    } for it in itens])
    df["_busca"] = (df["Título"] + " " + df["Autor"] + " " + df["Editora"] + " " + df["ISBN"] + " "
                    + df["Localização"]).map(lambda t: normalizar(t.replace("-", "")))
    return df


def acervo_atual() -> tuple[bytes, str, bool]:
    """Acervo enviado pelo usuário; se nenhum foi enviado, o acervo de exemplo."""
    if st.session_state.get("acervo"):
        b, nome = st.session_state["acervo"]
        return b, nome, False
    return EXEMPLO_JSON.read_bytes(), EXEMPLO_JSON.name, True


def cartoes_obras(grupos: list[pd.DataFrame]) -> str:
    """HTML dos cartões (capa + dados + referência ABNT) de uma página de resultados."""
    cartoes = []
    for g in grupos:
        p = g.iloc[0]
        tipos = sorted(set(g["Tipo"]))
        fis = int(g.loc[g["Tipo"] == "Físico", "Exemplares"].sum())
        urls = urls_capa([i for i in g["ISBN"] if i], [c for c in g["Capa"] if c])
        locais = [l for l in dict.fromkeys(g["Localização"]) if l]
        abnt = next((a for a in g["ABNT"] if a), "")
        badges = "".join(f'<span class="b {"v" if t == "Virtual" else "f"}">{t}</span>' for t in tipos)
        expl = (f"{fis} exemplar(es) físico(s)" if "Físico" in tipos else "Sem exemplares físicos")
        isbns = ", ".join(dict.fromkeys(i for i in g["ISBN"] if i)) or "—"
        anos = ", ".join(sorted({str(a) for a in g["Ano"] if a})) or "—"
        registros = ""
        if len(g) > 1:
            linhas = "".join(f"<li><b>{html.escape(r.Tipo)}</b> · {html.escape(str(r.Ano or '—'))} · "
                             f"{html.escape(r.Editora[:60])}"
                             f"{' · ' + str(r.Exemplares) + ' ex.' if r.Tipo == 'Físico' else ''}"
                             f"{' · ' + html.escape(r.Localização) if r.Localização else ''}</li>"
                             for r in g.itertuples())
            registros = f"<details><summary>{len(g)} registros no acervo</summary><ul>{linhas}</ul></details>"
        cartoes.append(f"""
        <div class="card">
          <div class="capa" data-urls='{html.escape(json.dumps(urls))}'>
            <img alt="Capa"><div class="sem">&#128213;<br>sem capa</div></div>
          <div class="info">
            <div class="t">{html.escape(p["Título"] or "(sem título)")}</div>
            <div class="a">{html.escape(p["Autor"] or "Autor não informado")}</div>
            <div class="badges">{badges}<span class="ex">{expl}</span></div>
            <div class="m"><span>Editora</span>{html.escape(p["Editora"] or "—")}</div>
            <div class="m"><span>Ano</span>{html.escape(anos)}<span style="margin-left:12px">ISBN</span>{html.escape(isbns)}</div>
            {f'<div class="m"><span>Localização</span>{html.escape(" | ".join(locais[:3]))}</div>' if locais else ''}
            {f'<details open><summary>Referência ABNT</summary><div class="abnt">{html.escape(abnt)}</div></details>' if abnt else ''}
            {registros}
          </div>
        </div>""")
    return "".join(cartoes)


def mostrar_cartoes(grupos: list[pd.DataFrame]):
    linhas = (len(grupos) + 1) // 2
    componente = f"""
    <html><head><style>
      body {{ margin:0; background:transparent; font-family:Inter,system-ui,'Segoe UI',sans-serif; color:#E6E7E8; }}
      .grid {{ display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; }}
      @media (max-width:760px) {{ .grid {{ grid-template-columns:1fr; }} }}
      .card {{ display:flex; gap:14px; background:#2B2F33; border:1px solid #3A3F44; border-radius:14px; padding:14px; min-width:0; }}
      .card:hover {{ border-color:#F28C28; }}
      .capa {{ flex:0 0 104px; height:150px; border-radius:8px; background:#24282C; border:1px solid #3A3F44;
               display:flex; align-items:center; justify-content:center; overflow:hidden; }}
      .capa img {{ max-width:100%; max-height:100%; display:none; }}
      .capa .sem {{ color:#8A9199; font-size:11px; text-align:center; display:none; }}
      .info {{ min-width:0; flex:1; }}
      .t {{ font-weight:700; font-size:15px; color:#fff; line-height:1.25; }}
      .a {{ color:#AEB4BA; font-size:12.5px; margin:3px 0 7px; }}
      .badges {{ display:flex; gap:6px; align-items:center; flex-wrap:wrap; margin-bottom:6px; }}
      .b {{ font-size:11px; font-weight:700; border-radius:6px; padding:2px 7px; }}
      .b.f {{ background:#F28C28; color:#16181A; }}
      .b.v {{ background:rgba(242,140,40,.14); color:#F28C28; border:1px solid rgba(242,140,40,.4); }}
      .ex {{ font-size:12px; color:#E6E7E8; }}
      .m {{ font-size:12px; color:#E6E7E8; margin-top:2px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }}
      .m span {{ color:#8A9199; margin-right:5px; }}
      details {{ margin-top:7px; font-size:12px; }}
      summary {{ cursor:pointer; color:#F28C28; font-weight:600; }}
      .abnt {{ background:#1E2124; border-left:3px solid #F28C28; border-radius:6px; padding:7px 9px; margin-top:5px; line-height:1.4; }}
      ul {{ margin:5px 0 0; padding-left:16px; color:#AEB4BA; }} li {{ margin-bottom:2px; }}
    </style></head><body><div class="grid">{cartoes_obras(grupos)}</div>
    <script>
      document.querySelectorAll('.capa').forEach(box => {{
        const urls = JSON.parse(box.dataset.urls); const img = box.querySelector('img'); let i = -1;
        const falhou = () => {{ img.style.display='none'; box.querySelector('.sem').style.display='block'; }};
        const prox = () => {{ i++; if (i >= urls.length) return falhou(); img.src = urls[i]; }};
        img.onerror = prox;
        img.onload = () => {{ if (img.naturalWidth < 60 || img.naturalHeight < 60) return prox(); img.style.display='block'; }};
        prox();
      }});
    </script></body></html>"""
    components.html(componente, height=min(1700, linhas * 300 + 20), scrolling=True)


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

pagina = st.session_state["pagina"]

entrada = st.session_state.get("entrada")
res: Resultado | None = None
nome_analise = ""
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
    if res is not None and res.base is not None and not res.base.empty:
        # Conferências manuais (aba A confirmar / ficha) ficam na sessão, separadas por par de arquivos
        st.session_state["_chave_atual"] = chave
        meta = historico.carregar_meta(chave)
        if meta is None:   # ex.: o servidor reiniciou e apagou o histórico com a sessão aberta
            historico.registrar(pdf_bytes, json_bytes, nome_pdf, nome_json, res.resumo)
            meta = historico.carregar_meta(chave)
        conf = historico.conferencias(chave)
        res = consolidar(res.base, res.detalhes, res.itens_acervo, conf, acervo_stats=res.acervo_stats)
        resumo_salvo = {k: v for k, v in res.resumo.items() if isinstance(v, (int, float, str))}
        if meta.get("resumo") != resumo_salvo:
            historico.salvar_conferencias(chave, conf, res.resumo)
        nome_analise = meta.get("nome", "")

if res is not None and entrada:
    st.session_state["_nome_analise"] = nome_analise

def nova_analise():
    """Tira os arquivos atuais (a análise fica salva no Histórico) e limpa os campos de envio."""
    for k in ("entrada", "acervo", "_chave_atual", "_nome_analise"):
        st.session_state.pop(k, None)
    st.session_state["_up_n"] = st.session_state.get("_up_n", 0) + 1   # novos campos de upload, vazios
    st.session_state["pagina"] = "arquivos"
    st.rerun()


def abrir_analise(aid: str):
    arquivos = historico.abrir(aid)
    if not arquivos:
        st.error("Os arquivos desta análise não estão mais no servidor. Reimporte o pacote .zip dela.")
        return
    p, j, n_p, n_j = arquivos
    st.session_state["entrada"] = (p, j, n_p, n_j)
    st.session_state["acervo"] = (j, n_j)
    st.session_state["pagina"] = "painel"
    st.rerun()


def data_br(iso: str) -> str:
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y às %H:%M")
    except (TypeError, ValueError):
        return "—"



# ------------------------------------------------------------------ menu lateral
ICONES = {
    "arquivos": ":material/upload_file:", "historico": ":material/history:", "painel": ":material/dashboard:", "disciplinas": ":material/school:",
    "referencias": ":material/format_list_bulleted:", "obras": ":material/menu_book:",
    "confirmar": ":material/help:", "fora_acervo": ":material/remove_shopping_cart:",
    "fora_padrao": ":material/rule:", "exportar": ":material/download:",
    "consultar": ":material/search:", "qualidade": ":material/fact_check:",
}
SECOES_MENU = [
    ("Início", ["arquivos", "historico"]),
    ("Auditoria do ementário", ["painel", "disciplinas", "referencias", "obras", "confirmar",
                                "fora_acervo", "fora_padrao", "exportar"]),
    ("Acervo da biblioteca", ["consultar", "qualidade"]),
]


def _rotulo_menu(k: str) -> str:
    """Nome da aba com contador de pendências, quando houver resultado."""
    if res is not None and res.resumo:
        pendentes = int(((res.obras["Situação"] == "A confirmar") & (res.obras["Conferência"] == "")).sum())
        contagem = {"confirmar": pendentes, "fora_acervo": len(res.nao_acervo),
                    "fora_padrao": len(res.fora_padrao)}.get(k)
        if contagem:
            return f"{PAGINAS[k]}  ·  {contagem}"
    return PAGINAS[k]


with st.sidebar:
    st.markdown('<div class="sb-marca"><span>PPC</span><div><b>Auditoria de Bibliografia</b>'
                '<small>Biblioteca Universitária</small></div></div>', unsafe_allow_html=True)
    for titulo, chaves in SECOES_MENU:
        st.markdown(f'<div class="sb-sec">{titulo}</div>', unsafe_allow_html=True)
        for k in chaves:
            ativo = k == pagina
            if st.button(_rotulo_menu(k), icon=ICONES[k], key=f"nav_{k}", width="stretch",
                         type="primary" if ativo else "tertiary"):
                if not ativo:
                    st.session_state["pagina"] = k
                    st.rerun()
    if entrada:
        st.markdown(f'<div class="sb-arq"><div class="sb-sec">Análise aberta</div>'
                    f'<div class="sb-nome">{html.escape(st.session_state.get("_nome_analise", ""))}</div>'
                    f'<div>📄 {html.escape(entrada[2])}</div><div>🗂️ {html.escape(entrada[3])}</div></div>',
                    unsafe_allow_html=True)
        if st.button("Nova análise", icon=":material/add:", key="nav_nova", width="stretch", type="secondary",
                     help="Fecha esta análise (ela continua no Histórico) e volta para o envio de arquivos."):
            nova_analise()
    else:
        st.markdown('<div class="sb-arq"><div class="sb-sec">Arquivos carregados</div>'
                    '<div>Nenhum ainda — comece por <b>Arquivos</b>.</div></div>', unsafe_allow_html=True)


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
        up_pdf = st.file_uploader("Ementário (PDF)", type=["pdf"], key=f"pdf_{st.session_state.get('_up_n', 0)}",
                                  help="PDF com as disciplinas, ementas e bibliografias básica e complementar.")
    with c2:
        up_json = st.file_uploader("Base do acervo (JSON)", type=["json"], key=f"json_{st.session_state.get('_up_n', 0)}",
                                   help="Exportação do acervo com título, autor, editora, ano, ISBN, tipo e exemplares.")
    b1, b2, b3, _ = st.columns([1.1, 1.3, 1.3, 1.7])
    processar_click = b1.button("Processar arquivos", type="primary", width="stretch",
                                disabled=not (up_pdf and up_json))
    exemplo_click = b2.button("Usar arquivos de exemplo", width="stretch")
    so_acervo_click = b3.button("Carregar só o acervo", width="stretch", disabled=not up_json,
                                help="Para consultar o acervo e ver a qualidade do cadastro sem enviar ementário.")
    if so_acervo_click and up_json:
        st.session_state["acervo"] = (up_json.getvalue(), up_json.name)
        st.session_state["_ir_para"] = "consultar"
        st.rerun()

    if exemplo_click or (processar_click and up_pdf and up_json):
        if exemplo_click:
            st.session_state["entrada"] = (EXEMPLO_PDF.read_bytes(), EXEMPLO_JSON.read_bytes(),
                                           EXEMPLO_PDF.name, EXEMPLO_JSON.name)
        else:
            st.session_state["entrada"] = (up_pdf.getvalue(), up_json.getvalue(), up_pdf.name, up_json.name)
        p, j, _, nome_j = st.session_state["entrada"]
        st.session_state["acervo"] = (j, nome_j)
        with st.spinner("Lendo o ementário, validando referências e cruzando com o acervo…"):
            try:
                novo = _processar(p, j, _hash(p, j), VERSAO_DADOS)
                historico.registrar(p, j, st.session_state["entrada"][2], nome_j, novo.resumo,
                                    nome="Exemplo — Engenharia Mecânica" if exemplo_click else None)
            except Exception as e:  # noqa: BLE001
                st.error(f"Não foi possível processar os arquivos: {e}")
                st.session_state.pop("entrada", None)
                st.stop()
        st.session_state["_ir_para"] = "painel"
        st.rerun()

    if res is not None:
        st.success(f"Análise aberta: **{nome_analise}** ({entrada[2]} × {entrada[3]}) — "
                   f"{res.resumo['referencias']} referências em {res.resumo['disciplinas']} disciplinas. "
                   "Para cruzar outros arquivos, envie-os acima: esta análise continua salva no **Histórico**.")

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

# ================================================================== HISTÓRICO
elif pagina == "historico":
    cabecalho("Histórico de análises",
              "Cada cruzamento de ementário + acervo fica salvo aqui, com as conferências feitas nele. "
              "Abra uma análise antiga a qualquer momento ou compare os resultados.")
    analises = historico.listar()
    aberta = st.session_state.get("_chave_atual") if entrada else None

    with st.expander("Importar uma análise salva (.zip)", icon=":material/upload:"):
        st.caption("Use o pacote baixado pelo botão “Baixar .zip” de uma análise — por exemplo, depois que o "
                   "servidor reiniciar ou para levar a análise para outro computador.")
        pacote = st.file_uploader("Pacote da análise", type=["zip"], key=f"zip_{st.session_state.get('_up_n', 0)}",
                                  label_visibility="collapsed")
        if pacote and st.button("Importar e abrir", type="primary"):
            try:
                aid = historico.importar_pacote(pacote.getvalue())
            except Exception as e:  # noqa: BLE001
                st.error(f"Pacote inválido: {e}")
            else:
                abrir_analise(aid)

    if not analises:
        st.markdown('<div class="vazio"><div class="grande">Nenhuma análise no histórico ainda</div>'
                    'Processe um ementário na seção <b>Arquivos</b> e ele aparece aqui.</div>', unsafe_allow_html=True)
    else:
        st.caption(f"{len(analises)} análise(s) · a mais recente primeiro · horário de Rondonópolis (MT)")
        if len(analises) > 1:
            with st.expander("Comparar análises", icon=":material/compare_arrows:"):
                comp = pd.DataFrame([{
                    "Análise": m.get("nome"), "Ementário": m.get("nome_pdf"), "Acervo": m.get("nome_acervo"),
                    "Disciplinas": m["resumo"].get("disciplinas"), "Referências": m["resumo"].get("referencias"),
                    "Formato válido (%)": round(100 * m["resumo"].get("validas", 0) / max(1, m["resumo"].get("referencias", 0))),
                    "Obras": m["resumo"].get("obras"),
                    "No acervo (%)": round(100 * m["resumo"].get("obras_no_acervo", 0) / max(1, m["resumo"].get("obras", 0))),
                    "A confirmar": m["resumo"].get("obras_a_confirmar"),
                    "Não encontradas": m["resumo"].get("obras_nao_encontradas"),
                    "Conferidas": len(m.get("conferencias", {})),
                } for m in analises])
                st.dataframe(comp, hide_index=True, width="stretch")

        for m in analises:
            aid, r_ = m["id"], m.get("resumo", {})
            atual = aid == aberta
            with st.container(key=f"card_h_{aid[:12]}"):
                h1, h2 = st.columns([3, 1.6], vertical_alignment="center")
                with h1:
                    st.markdown(
                        f'<div class="h-nome">{html.escape(m.get("nome", ""))}'
                        f'{" <span class=h-atual>aberta agora</span>" if atual else ""}</div>'
                        f'<div class="h-meta">Criada em {data_br(m.get("criada_em"))} · última abertura '
                        f'{data_br(m.get("aberta_em"))}</div>'
                        f'<div class="h-arq">📄 {html.escape(m.get("nome_pdf", ""))} &nbsp; 🗂️ '
                        f'{html.escape(m.get("nome_acervo", ""))}</div>'
                        f'<div class="h-kpis"><span><b>{r_.get("referencias", 0)}</b> referências</span>'
                        f'<span><b>{r_.get("disciplinas", 0)}</b> disciplinas</span>'
                        f'<span><b>{round(100 * r_.get("validas", 0) / max(1, r_.get("referencias", 0)))}%</b> no padrão</span>'
                        f'<span><b>{r_.get("obras_no_acervo", 0)}/{r_.get("obras", 0)}</b> obras no acervo</span>'
                        f'<span><b>{r_.get("obras_a_confirmar", 0)}</b> a confirmar</span>'
                        f'<span><b>{len(m.get("conferencias", {}))}</b> conferidas</span></div>',
                        unsafe_allow_html=True)
                with h2:
                    a1, a2 = st.columns(2)
                    if a1.button("Aberta" if atual else "Abrir", key=f"h_abrir_{aid}", type="primary",
                                 disabled=atual, width="stretch", icon=":material/open_in_new:"):
                        abrir_analise(aid)
                    with a2.popover("Mais", icon=":material/more_horiz:", width="stretch"):
                        novo_nome = st.text_input("Nome da análise", value=m.get("nome", ""), key=f"h_nome_{aid}")
                        if st.button("Salvar nome", key=f"h_ren_{aid}", width="stretch"):
                            historico.renomear(aid, novo_nome)
                            st.rerun()
                        if st.session_state.get("_zip_pronto") == aid:
                            st.download_button("Baixar .zip", historico.exportar_pacote(aid) or b"",
                                               f"analise_{normalizar(m.get('nome', 'ppc')).replace(' ', '_')}.zip",
                                               "application/zip", key=f"h_dl_{aid}", width="stretch",
                                               type="primary", icon=":material/download:")
                        elif st.button("Preparar .zip para baixar", key=f"h_zip_{aid}", width="stretch",
                                       help="Ementário + acervo + conferências. Serve para reimportar depois."):
                            st.session_state["_zip_pronto"] = aid
                            st.rerun()
                        st.divider()
                        if st.button("Excluir do histórico", key=f"h_del_{aid}", width="stretch",
                                     icon=":material/delete:", disabled=atual,
                                     help="Para excluir a análise aberta, abra outra ou clique em Nova análise."):
                            historico.excluir(aid)
                            st.rerun()

# ================================================================== CONSULTAR ACERVO
elif pagina == "consultar":
    j_bytes, j_nome, exemplo = acervo_atual()
    with st.spinner("Carregando o acervo…"):
        cat = _catalogo(j_bytes, _hash(j_bytes), VERSAO_DADOS)
    cabecalho("Consultar o acervo",
              "Pesquise qualquer obra da biblioteca por título, autor, editora, ISBN ou localização · "
              + f"{len(cat):,} registros em {j_nome}".replace(",", "."))
    if exemplo:
        st.caption("Usando o acervo de exemplo. Para consultar outro, envie o JSON na aba Arquivos.")
    q1, q2, q3, q4 = st.columns([3, 1, 1.2, 1.2])
    busca = q1.text_input("Pesquisar", placeholder="Ex.: calculo stewart, 9788521635932, shigley… e pressione Enter",
                          key="busca_cat")
    formato = q2.selectbox("Formato", ["Todos", "Físico", "Virtual"])
    exemp = q3.selectbox("Exemplares físicos", ["Todos", "Com exemplares", "Sem exemplares físicos"])
    ordem = q4.selectbox("Ordenar por", ["Título (A–Z)", "Mais exemplares", "Mais recentes"])

    termos = normalizar(busca.replace("-", "")).split()
    mascara = pd.Series(True, index=cat.index)
    for t in termos:
        mascara &= cat["_busca"].str.contains(t, regex=False)
    achados = cat[mascara]
    if formato != "Todos":
        obras_fmt = set(achados.loc[achados["Tipo"] == formato, "_obra"])
        achados = achados[achados["_obra"].isin(obras_fmt)]
    fis_por_obra = achados[achados["Tipo"] == "Físico"].groupby("_obra")["Exemplares"].sum()
    if exemp == "Com exemplares":
        achados = achados[achados["_obra"].isin(fis_por_obra[fis_por_obra > 0].index)]
    elif exemp == "Sem exemplares físicos":
        achados = achados[~achados["_obra"].isin(fis_por_obra[fis_por_obra > 0].index)]

    resumo = achados.groupby("_obra", sort=False).agg(
        titulo=("Título", "first"), exemplares=("Exemplares", "sum"),
        ano=("Ano", lambda a: max([int(x) for x in a if str(x).isdigit()] or [0])))
    if ordem == "Mais exemplares":
        resumo = resumo.sort_values(["exemplares", "titulo"], ascending=[False, True])
    elif ordem == "Mais recentes":
        resumo = resumo.sort_values(["ano", "titulo"], ascending=[False, True])
    else:
        resumo = resumo.assign(_t=resumo["titulo"].map(normalizar)).sort_values("_t")

    por_pagina = 12
    total_obras = len(resumo)
    paginas = max(1, -(-total_obras // por_pagina))
    pcol1, pcol2 = st.columns([4, 1])
    pcol1.markdown(f'<div class="contagem"><b>{total_obras:,}</b> obra(s) · <b>{len(achados):,}</b> registro(s) no acervo'
                   .replace(",", ".") + (" — catálogo completo" if not termos else "") + "</div>",
                   unsafe_allow_html=True)
    pag = pcol2.number_input("Página", 1, paginas, 1, key=f"pag_cat_{busca}_{formato}_{exemp}_{ordem}",
                             help=f"{paginas} página(s)")
    chaves = list(resumo.index[(pag - 1) * por_pagina: pag * por_pagina])
    if not chaves:
        st.markdown('<div class="vazio"><div class="grande">Nenhuma obra encontrada</div>'
                    'Tente menos palavras ou só o sobrenome do autor.</div>', unsafe_allow_html=True)
    else:
        grupos_df = achados[achados["_obra"].isin(chaves)]
        grupos = [grupos_df[grupos_df["_obra"] == k] for k in chaves]
        mostrar_cartoes(grupos)

# ================================================================== QUALIDADE DO ACERVO
elif pagina == "qualidade":
    j_bytes, j_nome, exemplo = acervo_atual()
    with st.spinner("Carregando o acervo…"):
        cat = _catalogo(j_bytes, _hash(j_bytes), VERSAO_DADOS)
    cabecalho("Qualidade do cadastro do acervo",
              f"Registros de {j_nome} com dados faltando ou inconsistentes — atrapalham a busca e o cruzamento.")
    probs = cat["Problemas"].str.split("; ").explode()
    probs = probs[probs.fillna("") != ""]
    contagem = probs.value_counts()
    ordem_p = ["Sem título (título no campo de autor)", "Sem título", "Sem autor", "ISBN inválido",
               "Sem ISBN", "Sem ano", "Físico sem localização"]
    tipos_p = [t for t in ordem_p if t in contagem.index] + [t for t in contagem.index if t not in ordem_p]
    dicas = {
        "Sem título (título no campo de autor)": "obra catalogada pelo título, mas o título ficou no campo de autor",
        "Sem título": "registro sem título — não aparece nas buscas",
        "Sem autor": "sem autor e sem entrada pelo título",
        "ISBN inválido": "dígito verificador não confere",
        "Sem ISBN": "comum em obras antigas; impede achar a capa",
        "Sem ano": "nem no campo ano nem na imprenta",
        "Físico sem localização": "não dá para achar na estante",
    }
    st.markdown('<div class="kpis">' + "".join(
        kpi({"Sem título (título no campo de autor)": "Título no campo autor"}.get(t, t),
            f"{int(contagem[t]):,}".replace(",", "."),
            f"{100 * contagem[t] / len(cat):.1f}% · {dicas.get(t, '')}", destaque=i < 2)
        for i, t in enumerate(tipos_p[:6])) + "</div>", unsafe_allow_html=True)

    f1, f2, f3 = st.columns([1.6, 1, 2])
    tipo_sel = f1.selectbox("Problema", tipos_p,
                            format_func=lambda t: f"{t} ({int(contagem[t]):,})".replace(",", "."))
    form_sel = f2.selectbox("Formato", ["Todos", "Físico", "Virtual"], key="q_formato")
    busca = f3.text_input("Pesquisar", placeholder="título, autor, ISBN… e Enter", key="busca_q")
    lista = cat[cat["Problemas"].str.split("; ").map(lambda ps: tipo_sel in ps)]
    if form_sel != "Todos":
        lista = lista[lista["Tipo"] == form_sel]
    lista = filtrar_texto(lista, busca, ["Título", "Autor", "ISBN", "Localização", "ABNT"])
    st.caption(f"{len(lista):,} registro(s)".replace(",", "."))
    colunas = ["Título", "Autor", "Tipo", "Editora", "Ano", "ISBN", "Exemplares", "Localização", "Problemas", "ABNT"]
    st.dataframe(lista[colunas], hide_index=True, width="stretch", height=520,
                 column_config={"Título": st.column_config.TextColumn(width="large"),
                                "ABNT": st.column_config.TextColumn("Referência ABNT do cadastro", width="large"),
                                "Exemplares": st.column_config.NumberColumn(format="%d")})
    st.download_button("Baixar esta lista (.csv)", lista[colunas].to_csv(index=False, sep=";").encode("utf-8-sig"),
                       f"acervo_{normalizar(tipo_sel).replace(' ', '_')}.csv", "text/csv")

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
        kpi("Exemplares das obras citadas", f"{r['exemplares']:,}".replace(",", "."),
            "exemplares físicos disponíveis"),
    ]) + "</div>", unsafe_allow_html=True)

    def _n(v):
        return f"{int(v):,}".replace(",", ".")

    tit = r.get("acervo_titulos", r["itens_acervo"]) or 0
    fis, vir = r.get("acervo_fisicos", 0), r.get("acervo_virtuais", 0)
    st.markdown('<div class="faixa">Acervo da biblioteca</div><div class="kpis k4">' + "".join([
        kpi("Títulos cadastrados", _n(tit), f"registros em <b>{html.escape(entrada[3])}</b>", destaque=True),
        kpi("Títulos físicos", _n(fis), f"<b>{100 * fis / max(1, tit):.0f}%</b> do acervo · "
            f"<b>{_n(r.get('acervo_exemplares', 0))}</b> exemplares", 100 * fis / max(1, tit)),
        kpi("Títulos virtuais", _n(vir), f"<b>{100 * vir / max(1, tit):.0f}%</b> do acervo · e-books",
            100 * vir / max(1, tit)),
        kpi("Exemplares físicos", _n(r.get("acervo_exemplares", 0)),
            f"média de <b>{r.get('acervo_exemplares', 0) / max(1, fis):.1f}</b> por título físico"),
    ]) + '</div><div class="faixa">Cruzamento ementário × acervo</div>', unsafe_allow_html=True)

    st.markdown('<div class="kpis k4">' + "".join([
        kpi("Encontradas", r["obras_encontradas"], "mesmo ISBN no acervo ou confirmadas"),
        kpi("A confirmar", r["obras_a_confirmar"], "achadas só por título/autor — confira na aba <b>A confirmar</b>",
            destaque=r["obras_a_confirmar"] > 0),
        kpi("Não encontradas", r["obras_nao_encontradas"], "candidatas a aquisição"),
        kpi("Conferidas", r["conferidas"], "revisadas manualmente nesta sessão"),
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
        filtro[["ID"] + COLUNAS_CSV + ["Situação"]], "t_refs", lambda row: ids_da_obra(res, int(row["ID"])), res, height=560,
        column_order=COLUNAS_CSV + ["Situação"],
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
               "Total de Citações", "Situação", "Tipo de Acervo", "Exemplares Físicos (Qtd)", "Disciplinas"]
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

# ================================================================== DISCIPLINAS
elif pagina == "disciplinas":
    refs = res.referencias
    cabecalho("Bibliografia por disciplina",
              "Básica e complementar de cada componente curricular, com a situação de cada referência.")
    d1, d2 = st.columns([3, 1.3])
    busca = d1.text_input("Procurar disciplina", placeholder="Ex.: calculo, termodinamica… e pressione Enter",
                          key="busca_disc")
    so_pend = d2.selectbox("Mostrar", ["Todas as disciplinas", "Só com pendências"])
    tab = refs.groupby("Disciplina").agg(
        n=("ID", "size"),
        fora=("Presente no Acervo?", lambda s: int((s == "Não").sum())),
        conf=("Situação", lambda s: int((s == "A confirmar").sum())),
        invalidas=("Formato Válido?", lambda s: int((s == "Não").sum()))).reset_index()
    tab = filtrar_texto(tab, busca, ["Disciplina"])
    if so_pend != "Todas as disciplinas":
        tab = tab[(tab["fora"] + tab["conf"] + tab["invalidas"]) > 0]
    st.caption(f"{len(tab)} disciplina(s) exibida(s) de {refs['Disciplina'].nunique()} · "
               "✓ encontrada · ? a confirmar · ✗ não encontrada · ⚠ fora do padrão ABNT")
    icone = {"Encontrado": ('ok', '✓'), "A confirmar": ('cf', '?'), "Não encontrado": ('no', '✗')}
    for d in tab.itertuples():
        partes = [f"{d.n} refs"]
        if d.fora: partes.append(f"{d.fora} fora do acervo")
        if d.conf: partes.append(f"{d.conf} a confirmar")
        if d.invalidas: partes.append(f"{d.invalidas} fora do padrão")
        with st.expander(f"**{d.Disciplina}** — " + " · ".join(partes), expanded=len(tab) <= 2):
            for tipo in ("Básica", "Complementar"):
                sub = refs[(refs["Disciplina"] == d.Disciplina) & (refs["Tipo de Bibliografia"] == tipo)]
                if sub.empty:
                    continue
                itens_html = ""
                for _, r in sub.iterrows():
                    classe, marca = icone[r["Situação"]]
                    if r["Situação"] == "Não encontrado":
                        acervo = "não está no acervo"
                    else:
                        acervo = f'{r["Situação"].lower()} · {r["Tipo de Acervo"]}'
                        if r["Exemplares Físicos (Qtd)"]:
                            acervo += f' · {r["Exemplares Físicos (Qtd)"]} exemplar(es) físico(s)'
                    aviso = ' <span class="lw">⚠ fora do padrão</span>' if r["Formato Válido?"] == "Não" else ""
                    itens_html += (f'<li><span class="mk {classe}">{marca}</span><div>'
                                   f'{html.escape(r["Referência Extraída"])}'
                                   f'<div class="ls">{html.escape(acervo)}{aviso}</div></div></li>')
                st.markdown(f'<div class="disc-sec">Referências {"básicas" if tipo == "Básica" else "complementares"}'
                            f'</div><ol class="disc-l">{itens_html}</ol>', unsafe_allow_html=True)
    st.caption("Para ver a capa e conferir uma obra, abra a aba Referências ou Obras e clique na linha.")

# ================================================================== A CONFIRMAR
elif pagina == "confirmar":
    obras = res.obras
    cabecalho("Obras a confirmar",
              "Achadas no acervo só por título e autor, sem o mesmo ISBN — pode ser outra edição ou um homônimo. "
              "Clique na linha, confira capa, edição e ano, e registre o resultado.")
    r = res.resumo
    pendentes = obras[(obras["Situação"] == "A confirmar") & (obras["Conferência"] == "")]
    st.markdown('<div class="kpis k4">' + "".join([
        kpi("Pendentes", len(pendentes), "ainda sem conferência", destaque=len(pendentes) > 0),
        kpi("Conferidas", r["conferidas"], "nesta sessão"),
        kpi("Encontradas", r["obras_encontradas"], "ISBN ou conferidas"),
        kpi("Não encontradas", r["obras_nao_encontradas"], "incluindo as descartadas na conferência"),
    ]) + "</div>", unsafe_allow_html=True)
    c1, c2 = st.columns([3, 1.4])
    busca = c1.text_input("Pesquisar", placeholder="Autor, título, disciplina… e pressione Enter", key="busca_conf")
    ver = c2.selectbox("Mostrar", ["Pendentes", "Já conferidas", "Todas a confirmar ou conferidas"])
    if ver == "Pendentes":
        lista = pendentes
    elif ver == "Já conferidas":
        lista = obras[obras["Conferência"] != ""]
    else:
        lista = obras[(obras["Situação"] == "A confirmar") | (obras["Conferência"] != "")]
    lista = filtrar_texto(lista, busca, ["Obra", "Disciplinas", "Referência"])
    st.caption(f"{len(lista)} obra(s)")
    dica_clique()
    colunas = ["Obra", "Situação", "Conferência", "Tipo de Acervo", "Exemplares Físicos (Qtd)", "Disciplinas"]
    tabela_clicavel(
        lista[["IDs"] + colunas], "t_conf", lambda row: [int(i) for i in row["IDs"]], res, height=520,
        column_order=colunas,
        column_config={"Obra": st.column_config.TextColumn(width="large"),
                       "Conferência": st.column_config.TextColumn(width="medium"),
                       "Exemplares Físicos (Qtd)": st.column_config.NumberColumn("Exemplares", format="%d"),
                       "Disciplinas": st.column_config.TextColumn(width="medium")})
    diag = obras[(obras["Situação"] == "A confirmar") | (obras["Conferência"] != "")][
        ["Obra", "ISBN", "Situação", "Conferência", "Tipo de Acervo", "Exemplares Físicos (Qtd)", "Disciplinas", "Referência"]]
    st.download_button("Baixar diagnóstico da conferência (.csv)", diag.to_csv(index=False, sep=";").encode("utf-8-sig"),
                       "diagnostico_conferencia.csv", "text/csv")
    st.caption("As conferências ficam guardadas enquanto esta aba do navegador estiver aberta e entram no CSV e no PDF "
               "da aba Exportar. Baixe o diagnóstico para não perder o trabalho.")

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
            pdf_rel = _pdf(res, _hash(pdf_bytes, json_bytes), nome_pdf, nome_json, VERSAO_DADOS,
                           json.dumps(res.conferencias, sort_keys=True, default=str))
        st.download_button("Baixar relatório (.pdf)", pdf_rel, f"{base_nome}_relatorio.pdf",
                           "application/pdf", type="primary", width="stretch")

st.markdown('<div class="rodape">Sistema de Auditoria e Análise de Bibliografia de PPCs · '
            'feito em <b>Python</b> com Streamlit, pdfplumber, rapidfuzz e reportlab</div>',
            unsafe_allow_html=True)
