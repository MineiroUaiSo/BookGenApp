"""Utilidades de ambiente para os notebooks: Colab x local, Drive, pasta da execucao (retomavel), repositorio, GPU.

Fora do Colab (testes/nbconvert) o Drive NAO e montado: cai numa pasta local (env MEDLENS_RUNS ou ~/MedLens_runs).
"""
from __future__ import annotations

import datetime as _dt
import os
import subprocess
import sys
from pathlib import Path
from typing import Callable, Optional

DRIVE_SUBDIR = "MedLens/treinos"


def in_colab() -> bool:
    return "google.colab" in sys.modules or bool(os.environ.get("COLAB_RELEASE_TAG") or os.environ.get("COLAB_GPU"))


def mount_drive(log: Callable = print) -> Path:
    """Colab: monta o Google Drive e devolve /content/drive/MyDrive/MedLens/treinos. Fora do Colab: pasta local."""
    if in_colab():
        try:
            from google.colab import drive  # type: ignore
            drive.mount("/content/drive")
            root = Path("/content/drive/MyDrive") / DRIVE_SUBDIR
            root.mkdir(parents=True, exist_ok=True)
            return root
        except Exception as e:  # pragma: no cover
            log(f"AVISO: nao consegui montar o Drive ({e}); usando /content/medlens_treinos (some ao fechar a sessao)")
            root = Path("/content/medlens_treinos")
            root.mkdir(parents=True, exist_ok=True)
            return root
    root = Path(os.environ.get("MEDLENS_RUNS", Path.home() / "MedLens_runs")) / "treinos"
    root.mkdir(parents=True, exist_ok=True)
    log(f"(fora do Colab) Drive nao montado; usando pasta local: {root}")
    return root


def run_dir(root: Path, notebook: str, run_date: str = "", resume: bool = True) -> Path:
    """<root>/<notebook>/<data>/ . run_date vazio: retoma a execucao mais recente SEM marcador DONE; senao cria a de hoje."""
    base = Path(root) / notebook
    base.mkdir(parents=True, exist_ok=True)
    if run_date:
        d = base / run_date
    else:
        cands = sorted(p for p in base.iterdir() if p.is_dir() and not (p / "DONE").exists()) if resume else []
        d = cands[-1] if cands else base / _dt.date.today().isoformat()
    d.mkdir(parents=True, exist_ok=True)
    return d


def mark_done(d: Path) -> None:
    (Path(d) / "DONE").write_text(_dt.datetime.now().isoformat())


def find_backend(start: Optional[Path] = None) -> Optional[Path]:
    """Procura backend/train_rx subindo a partir de `start` (cwd) — usado fora do Colab (repo ja presente)."""
    p = Path(start or Path.cwd()).resolve()
    for q in [p, *p.parents]:
        if (q / "backend" / "train_rx").is_dir():
            return q / "backend"
        if (q / "train_rx").is_dir() and q.name == "backend":
            return q
    return None


def setup_repo(repo_url: str, branch: str, dest: str = "/content/BookGenApp", log: Callable = print) -> Path:
    """Devolve o caminho de backend/ e o poe em sys.path. Local: usa o repo existente. Colab: git clone da branch."""
    be = find_backend()
    if be is None:
        d = Path(dest)
        if not d.exists():
            subprocess.check_call(["git", "clone", "--depth", "1", "--branch", branch, repo_url, str(d)])
        else:
            subprocess.call(["git", "-C", str(d), "pull", "--ff-only"])
        be = d / "backend"
    if str(be) not in sys.path:
        sys.path.insert(0, str(be))
    commit = "?"
    try:
        commit = subprocess.check_output(["git", "-C", str(be), "rev-parse", "--short", "HEAD"]).decode().strip()
    except Exception:
        pass
    log(f"repositorio: {be.parent} @ {commit}")
    return be


def gpu_info() -> dict:
    try:
        import torch
        if torch.cuda.is_available():
            return {"cuda": True, "name": torch.cuda.get_device_name(0),
                    "mem_gb": round(torch.cuda.get_device_properties(0).total_memory / 1e9, 1)}
    except Exception:
        pass
    return {"cuda": False, "name": "CPU", "mem_gb": 0}
