"""Histórico de análises: cada cruzamento (ementário + acervo) fica guardado e pode ser reaberto.

Estrutura no disco (pasta HISTORICO_DIR, padrão: .historico/ ao lado do app):
    arquivos/<sha1>            conteúdo dos PDFs/JSONs (um arquivo repetido é guardado uma vez só)
    analises/<id>.json         metadados: nome, data, nomes dos arquivos, resumo e conferências

O id da análise é o hash do par de arquivos: processar o mesmo par de novo reabre a mesma análise.

Atenção: no Streamlit Community Cloud o disco é apagado quando o app reinicia. Para guardar de vez,
use exportar_pacote() / importar_pacote() (um .zip com os dois arquivos e as conferências).
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

FUSO = ZoneInfo("America/Cuiaba")   # Rondonópolis-MT
PASTA = Path(os.environ.get("HISTORICO_DIR", Path(__file__).resolve().parent.parent / ".historico"))


def _pastas() -> tuple[Path, Path]:
    """Cria as pastas. Se a pasta do app não aceitar gravação, usa a pasta temporária do sistema."""
    global PASTA
    try:
        arq, ana = PASTA / "arquivos", PASTA / "analises"
        arq.mkdir(parents=True, exist_ok=True)
        ana.mkdir(parents=True, exist_ok=True)
        teste = ana / ".escrita"
        teste.write_text("ok")
        teste.unlink()
    except OSError:
        PASTA = Path(tempfile.gettempdir()) / "historico_ppc"
        arq, ana = PASTA / "arquivos", PASTA / "analises"
        arq.mkdir(parents=True, exist_ok=True)
        ana.mkdir(parents=True, exist_ok=True)
    return arq, ana


def _hash(dados: bytes) -> str:
    return hashlib.sha1(dados).hexdigest()


def id_analise(pdf: bytes, acervo: bytes) -> str:
    h = hashlib.sha1()
    h.update(pdf)
    h.update(acervo)
    return h.hexdigest()


def _gravar_json(caminho: Path, dados: dict):
    """Escrita atômica: grava num temporário e troca, para dois usuários não corromperem o arquivo."""
    fd, tmp = tempfile.mkstemp(dir=caminho.parent, suffix=".tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=1, default=str)
    os.replace(tmp, caminho)


def _guardar_arquivo(dados: bytes) -> str:
    arq, _ = _pastas()
    h = _hash(dados)
    destino = arq / h
    if not destino.exists():
        destino.write_bytes(dados)
    return h


def agora() -> str:
    return datetime.now(FUSO).isoformat(timespec="seconds")


def registrar(pdf: bytes, acervo: bytes, nome_pdf: str, nome_acervo: str, resumo: dict,
              nome: str | None = None) -> str:
    """Salva (ou atualiza) a análise do par de arquivos e devolve o id."""
    _, ana = _pastas()
    aid = id_analise(pdf, acervo)
    caminho = ana / f"{aid}.json"
    meta = carregar_meta(aid) or {}
    meta.update({
        "id": aid,
        "nome": meta.get("nome") or nome or Path(nome_pdf).stem.replace("_", " "),
        "criada_em": meta.get("criada_em") or agora(),
        "aberta_em": agora(),
        "nome_pdf": nome_pdf, "nome_acervo": nome_acervo,
        "hash_pdf": _guardar_arquivo(pdf), "hash_acervo": _guardar_arquivo(acervo),
        "resumo": {k: v for k, v in resumo.items() if isinstance(v, (int, float, str))},
        "conferencias": meta.get("conferencias", {}),
    })
    _gravar_json(caminho, meta)
    return aid


def carregar_meta(aid: str) -> dict | None:
    _, ana = _pastas()
    caminho = ana / f"{aid}.json"
    if not caminho.exists():
        return None
    try:
        return json.loads(caminho.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def listar() -> list[dict]:
    _, ana = _pastas()
    itens = []
    for c in ana.glob("*.json"):
        try:
            itens.append(json.loads(c.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            continue
    return sorted(itens, key=lambda m: m.get("aberta_em", ""), reverse=True)


def abrir(aid: str) -> tuple[bytes, bytes, str, str] | None:
    """Arquivos da análise (pdf, acervo, nome_pdf, nome_acervo), ou None se não existirem mais."""
    meta = carregar_meta(aid)
    if not meta:
        return None
    arq, _ = _pastas()
    p, j = arq / meta["hash_pdf"], arq / meta["hash_acervo"]
    if not (p.exists() and j.exists()):
        return None
    meta["aberta_em"] = agora()
    _gravar_json(_pastas()[1] / f"{aid}.json", meta)
    return p.read_bytes(), j.read_bytes(), meta["nome_pdf"], meta["nome_acervo"]


def conferencias(aid: str) -> dict[int, dict]:
    meta = carregar_meta(aid) or {}
    return {int(k): v for k, v in meta.get("conferencias", {}).items()}


def salvar_conferencias(aid: str, confs: dict[int, dict], resumo: dict | None = None):
    meta = carregar_meta(aid)
    if not meta:
        return
    meta["conferencias"] = {str(k): v for k, v in confs.items()}
    meta["alterada_em"] = agora()
    if resumo:
        meta["resumo"] = {k: v for k, v in resumo.items() if isinstance(v, (int, float, str))}
    _gravar_json(_pastas()[1] / f"{aid}.json", meta)


def renomear(aid: str, nome: str):
    meta = carregar_meta(aid)
    if meta and nome.strip():
        meta["nome"] = nome.strip()
        _gravar_json(_pastas()[1] / f"{aid}.json", meta)


def excluir(aid: str):
    """Remove a análise e os arquivos que nenhuma outra análise usa."""
    arq, ana = _pastas()
    (ana / f"{aid}.json").unlink(missing_ok=True)
    em_uso = {h for m in listar() for h in (m.get("hash_pdf"), m.get("hash_acervo"))}
    for f in arq.iterdir():
        if f.name not in em_uso:
            f.unlink(missing_ok=True)


def exportar_pacote(aid: str) -> bytes | None:
    """.zip com o ementário, o acervo e analise.json (nome, resumo e conferências)."""
    meta = carregar_meta(aid)
    arquivos = abrir(aid)
    if not meta or not arquivos:
        return None
    pdf, acervo, nome_pdf, nome_acervo = arquivos
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("analise.json", json.dumps(meta, ensure_ascii=False, indent=1, default=str))
        z.writestr(f"ementario/{Path(nome_pdf).name}", pdf)
        z.writestr(f"acervo/{Path(nome_acervo).name}", acervo)
    return buf.getvalue()


def importar_pacote(dados: bytes) -> str:
    """Restaura uma análise exportada. Devolve o id."""
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nomes = z.namelist()
        meta = json.loads(z.read("analise.json").decode("utf-8"))
        pdf_nome = next(n for n in nomes if n.startswith("ementario/") and not n.endswith("/"))
        ac_nome = next(n for n in nomes if n.startswith("acervo/") and not n.endswith("/"))
        pdf, acervo = z.read(pdf_nome), z.read(ac_nome)
    aid = registrar(pdf, acervo, Path(pdf_nome).name, Path(ac_nome).name, meta.get("resumo", {}),
                    nome=meta.get("nome"))
    atual = carregar_meta(aid)
    atual["nome"] = meta.get("nome") or atual["nome"]
    atual["criada_em"] = meta.get("criada_em") or atual["criada_em"]
    atual["conferencias"] = {**meta.get("conferencias", {}), **atual.get("conferencias", {})}
    _gravar_json(_pastas()[1] / f"{aid}.json", atual)
    return aid
