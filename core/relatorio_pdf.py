"""Módulo D (parte 2) — Relatório Gerencial de Análise Bibliográfica em PDF (reportlab)."""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

from .analise import Resultado

CHUMBO = colors.HexColor("#2B2F33")
CHUMBO_2 = colors.HexColor("#3A3F44")
CINZA = colors.HexColor("#6B7278")
CINZA_CLARO = colors.HexColor("#E6E7E8")
ZEBRA = colors.HexColor("#F4F4F5")
LARANJA = colors.HexColor("#F28C28")
LARANJA_ESCURO = colors.HexColor("#C2650A")
LARANJA_CLARO = colors.HexColor("#FDEBD9")

_FONTES = Path(__file__).resolve().parent.parent / "assets" / "fonts"
try:
    pdfmetrics.registerFont(TTFont("Base", str(_FONTES / "DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont("Base-Bold", str(_FONTES / "DejaVuSans-Bold.ttf")))
    F, FB = "Base", "Base-Bold"
except Exception:  # pragma: no cover - fallback sem as fontes empacotadas
    F, FB = "Helvetica", "Helvetica-Bold"

S = {
    "h1": ParagraphStyle("h1", fontName=FB, fontSize=15, leading=19, textColor=CHUMBO, spaceBefore=4, spaceAfter=6),
    "h2": ParagraphStyle("h2", fontName=FB, fontSize=11.5, leading=15, textColor=LARANJA_ESCURO, spaceBefore=10, spaceAfter=4),
    "p": ParagraphStyle("p", fontName=F, fontSize=8.8, leading=12.5, textColor=CHUMBO),
    "nota": ParagraphStyle("nota", fontName=F, fontSize=7.8, leading=10.5, textColor=CINZA),
    "cel": ParagraphStyle("cel", fontName=F, fontSize=7.2, leading=9.2, textColor=CHUMBO),
    "cel_c": ParagraphStyle("cel_c", fontName=F, fontSize=7.2, leading=9.2, textColor=CHUMBO, alignment=TA_CENTER),
    "cab": ParagraphStyle("cab", fontName=FB, fontSize=7.2, leading=9.2, textColor=colors.white),
    "cab_c": ParagraphStyle("cab_c", fontName=FB, fontSize=7.2, leading=9.2, textColor=colors.white, alignment=TA_CENTER),
    "kpi_v": ParagraphStyle("kpi_v", fontName=FB, fontSize=17, leading=20, textColor=CHUMBO),
    "kpi_l": ParagraphStyle("kpi_l", fontName=F, fontSize=7.2, leading=9, textColor=CINZA),
}

LARGURA = A4[0] - 30 * mm


def _p(txt, estilo="cel"):
    return Paragraph(escape(str(txt)), S[estilo])


def _tabela(cabecalho, linhas, larguras, centralizar=()):
    dados = [[_p(c, "cab_c" if i in centralizar else "cab") for i, c in enumerate(cabecalho)]]
    for ln in linhas:
        dados.append([c if isinstance(c, Paragraph) else _p(c, "cel_c" if i in centralizar else "cel")
                      for i, c in enumerate(ln)])
    t = Table(dados, colWidths=larguras, repeatRows=1)
    estilo = [
        ("BACKGROUND", (0, 0), (-1, 0), CHUMBO),
        ("LINEBELOW", (0, 0), (-1, 0), 1.6, LARANJA),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("LINEBELOW", (0, 1), (-1, -1), 0.25, CINZA_CLARO),
    ]
    for i in range(1, len(dados)):
        if i % 2 == 0:
            estilo.append(("BACKGROUND", (0, i), (-1, i), ZEBRA))
    t.setStyle(TableStyle(estilo))
    return t


def _kpis(itens):
    celulas = []
    for valor, rotulo in itens:
        celulas.append([Paragraph(escape(str(valor)), S["kpi_v"]), Paragraph(escape(rotulo), S["kpi_l"])])
    larg = LARGURA / len(itens)
    t = Table([[Table([[c[0]], [c[1]]], colWidths=[larg - 8]) for c in celulas]], colWidths=[larg] * len(itens))
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F7F7F8")),
        ("LINEABOVE", (0, 0), (-1, 0), 2.2, LARANJA),
        ("LINEAFTER", (0, 0), (-2, -1), 0.6, colors.white),
        ("LEFTPADDING", (0, 0), (-1, -1), 6), ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    return t


def _pct(a, b):
    return f"{(100 * a / b):.0f}%" if b else "—"


def gerar_pdf(res: Resultado, nome_ementario: str = "ementário.pdf", nome_acervo: str = "acervo.json") -> bytes:
    buf = io.BytesIO()
    gerado_em = datetime.now().strftime("%d/%m/%Y %H:%M")

    def moldura(c, doc):
        w, h = A4
        c.saveState()
        if doc.page == 1:
            c.setFillColor(CHUMBO); c.rect(0, h - 46 * mm, w, 46 * mm, stroke=0, fill=1)
            c.setFillColor(LARANJA); c.rect(0, h - 47.6 * mm, w, 1.6 * mm, stroke=0, fill=1)
            c.setFillColor(LARANJA); c.setFont(FB, 8.5)
            c.drawString(15 * mm, h - 15 * mm, "BIBLIOTECA UNIVERSITÁRIA · AUDITORIA DE PPC")
            c.setFillColor(colors.white); c.setFont(FB, 19)
            c.drawString(15 * mm, h - 26 * mm, "Relatório Gerencial de Análise Bibliográfica")
            c.setFont(F, 8.6); c.setFillColor(colors.HexColor("#C9CDD1"))
            c.drawString(15 * mm, h - 34 * mm, f"Ementário: {nome_ementario}   ·   Acervo: {nome_acervo}")
            c.drawString(15 * mm, h - 39.5 * mm, f"Gerado em {gerado_em}")
        else:
            c.setFillColor(CHUMBO); c.rect(0, h - 12 * mm, w, 12 * mm, stroke=0, fill=1)
            c.setFillColor(LARANJA); c.rect(0, h - 12.8 * mm, w, 0.8 * mm, stroke=0, fill=1)
            c.setFillColor(colors.white); c.setFont(FB, 8)
            c.drawString(15 * mm, h - 7.6 * mm, "Relatório Gerencial de Análise Bibliográfica")
            c.setFont(F, 7.5); c.setFillColor(colors.HexColor("#C9CDD1"))
            c.drawRightString(w - 15 * mm, h - 7.6 * mm, nome_ementario)
        c.setStrokeColor(CINZA_CLARO); c.setLineWidth(0.5)
        c.line(15 * mm, 12 * mm, w - 15 * mm, 12 * mm)
        c.setFont(F, 7); c.setFillColor(CINZA)
        c.drawString(15 * mm, 8 * mm, "Sistema de Auditoria e Análise de Bibliografia de PPCs")
        c.setFillColor(LARANJA_ESCURO); c.setFont(FB, 7.5)
        c.drawRightString(w - 15 * mm, 8 * mm, f"Página {doc.page}")
        c.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm,
                            topMargin=19 * mm, bottomMargin=17 * mm,
                            title="Relatório Gerencial de Análise Bibliográfica",
                            author="Sistema de Auditoria de PPCs")
    r = res.resumo
    hist = []
    hist.append(Spacer(1, 33 * mm))

    # ---------------- Resumo ----------------
    hist.append(Paragraph("Resumo executivo", S["h1"]))
    hist.append(_kpis([
        (r["disciplinas"], "disciplinas analisadas"),
        (r["referencias"], "referências citadas"),
        (r["obras"], "obras distintas"),
        (_pct(r["validas"], r["referencias"]), "referências no padrão"),
        (_pct(r["obras_no_acervo"], r["obras"]), "obras no acervo"),
        (r["exemplares"], "exemplares físicos"),
    ]))
    def _n(v):
        return f"{int(v):,}".replace(",", ".")
    tit = r.get("acervo_titulos", r.get("itens_acervo", 0)) or 0
    fis, vir = r.get("acervo_fisicos", 0), r.get("acervo_virtuais", 0)
    hist.append(Spacer(1, 2.5 * mm))
    hist.append(Paragraph("ACERVO DA BIBLIOTECA", ParagraphStyle("faixa", parent=S["kpi_l"], fontName=FB,
                                                                  textColor=LARANJA_ESCURO)))
    hist.append(Spacer(1, 1 * mm))
    hist.append(_kpis([
        (_n(tit), "títulos cadastrados"),
        (_n(fis), f"títulos físicos ({_pct(fis, tit)})"),
        (_n(vir), f"títulos virtuais ({_pct(vir, tit)})"),
        (_n(r.get("acervo_exemplares", 0)), "exemplares físicos no acervo"),
    ]))
    hist.append(Spacer(1, 4 * mm))
    hist.append(Paragraph(
        f"Foram extraídas <b>{r['referencias']}</b> referências ({r['basicas']} na bibliografia básica e "
        f"{r['complementares']} na complementar) de <b>{r['disciplinas']}</b> componentes curriculares, que correspondem "
        f"a <b>{r['obras']}</b> obras distintas. <b>{r['validas']}</b> referências atendem aos requisitos mínimos de "
        f"formatação e <b>{r['obras_no_acervo']}</b> obras foram localizadas na base do acervo "
        f"(<b>{r.get('obras_encontradas', 0)}</b> confirmadas e <b>{r.get('obras_a_confirmar', 0)}</b> achadas só por "
        f"título e autor, a confirmar) "
        f"— o acervo tem <b>{_n(tit)}</b> títulos cadastrados, <b>{_n(fis)}</b> físicos e <b>{_n(vir)}</b> virtuais. "
        f"<b>{len(res.nao_acervo)}</b> obras não constam no acervo e "
        f"<b>{len(res.fora_padrao)}</b> referências estão fora do padrão.", S["p"]))
    hist.append(Spacer(1, 2 * mm))
    hist.append(Paragraph(
        "Critério de formato válido: a referência deve conter autoria (SOBRENOME, Nome), título, local, editora e ano "
        "(edição, volume e ISBN quando aplicáveis, com ISBN de dígito verificador correto). A correspondência com o acervo é "
        "feita pelo ISBN e, na falta dele, por título e sobrenome do primeiro autor (comparação aproximada).", S["nota"]))

    # ---------------- 1. Frequência e disponibilidade ----------------
    hist.append(Paragraph("1. Frequência de citação e disponibilidade", S["h1"]))
    hist.append(Paragraph(
        "Todas as obras citadas no ementário, ordenadas pelo número de disciplinas que as utilizam. "
        "<b>Disc.</b> = disciplinas que citam a obra; <b>Bás.</b>/<b>Comp.</b> = vezes citada como bibliografia básica/complementar; "
        "<b>Exempl.</b> = exemplares físicos disponíveis.", S["nota"]))
    hist.append(Spacer(1, 2 * mm))
    linhas = []
    for i, o in res.obras.iterrows():
        obra = Paragraph(f"{escape(o['Obra'])}" + (f"<br/><font color='#6B7278' size='6.4'>ISBN {escape(o['ISBN'])}</font>"
                                                    if o["ISBN"] else ""), S["cel"])
        acervo = o["Tipo de Acervo"]
        if o.get("Situação") == "A confirmar":
            acervo += " (a confirmar)"
        cor = "#C2650A" if o["Tipo de Acervo"] == "Inexistente" else "#2B2F33"
        linhas.append([str(i + 1), obra, o["Disciplinas (Qtd)"], o["Citações Básica"], o["Citações Complementar"],
                       Paragraph(f"<font color='{cor}'>{escape(acervo)}</font>", S["cel_c"]),
                       o["Exemplares Físicos (Qtd)"] if o["Exemplares Físicos (Qtd)"] else "—"])
    w = LARGURA
    hist.append(_tabela(["#", "Obra", "Disc.", "Bás.", "Comp.", "Acervo", "Exempl."], linhas,
                        [8 * mm, w - 8 * mm - 3 * 12 * mm - 22 * mm - 15 * mm, 12 * mm, 12 * mm, 12 * mm, 22 * mm, 15 * mm],
                        centralizar=(0, 2, 3, 4, 5, 6)))

    # ---------------- 2. Inconsistências ----------------
    hist.append(PageBreak())
    hist.append(Paragraph("2. Inconsistências e pendências", S["h1"]))
    hist.append(Paragraph(f"2.1 Obras não encontradas no acervo ({len(res.nao_acervo)})", S["h2"]))
    hist.append(Paragraph("Candidatas a aquisição. Ordenadas pela quantidade de citações como bibliografia básica.", S["nota"]))
    hist.append(Spacer(1, 2 * mm))
    if res.nao_acervo.empty:
        hist.append(Paragraph("Nenhuma pendência: todas as obras foram localizadas no acervo.", S["p"]))
    else:
        linhas = [[str(i + 1), o["Referência"], o["Disciplinas"], o["Básica"], o["Complementar"]]
                  for i, o in res.nao_acervo.iterrows()]
        hist.append(_tabela(["#", "Referência", "Disciplinas", "Bás.", "Comp."], linhas,
                            [8 * mm, w * 0.52, w - 8 * mm - w * 0.52 - 24 * mm, 12 * mm, 12 * mm], centralizar=(0, 3, 4)))

    hist.append(Paragraph(f"2.2 Referências fora do padrão de formatação ({len(res.fora_padrao)})", S["h2"]))
    hist.append(Spacer(1, 2 * mm))
    if res.fora_padrao.empty:
        hist.append(Paragraph("Todas as referências atendem aos requisitos mínimos de formatação.", S["p"]))
    else:
        linhas = []
        for i, o in res.fora_padrao.iterrows():
            disc = Paragraph(f"{escape(o['Disciplina'])}<br/><font color='#6B7278' size='6.4'>"
                             f"{escape(o['Tipo de Bibliografia'])}</font>", S["cel"])
            prob = Paragraph("<br/>".join("• " + escape(p) for p in o["Problemas de Formatação"].split("; ")),
                             ParagraphStyle("pr", parent=S["cel"], textColor=LARANJA_ESCURO))
            linhas.append([str(i + 1), disc, o["Referência Extraída"], prob])
        hist.append(_tabela(["#", "Disciplina", "Referência", "Problemas"], linhas,
                            [8 * mm, 34 * mm, w - 8 * mm - 34 * mm - 50 * mm, 50 * mm], centralizar=(0,)))

    doc.build(hist, onFirstPage=moldura, onLaterPages=moldura)
    return buf.getvalue()
