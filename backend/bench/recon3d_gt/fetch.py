"""Baixa um subconjunto pequeno do TotalSegmentator v2 (CC BY 4.0) via espelho HF "YongchengYAO/TotalSegmentator-CT-Lite"
(Zenodo 10047292 bloqueado neste ambiente). Lê só os membros necessários dos zips por requisições de faixa (HTTP range),
um caso por vez, sem baixar os 22 GB.

Seleção (determinística): splits 'test' e 'val' do próprio TotalSegmentator, tipo de estudo com tórax, e máscara com
pulmões completos (sem tocar o 1º/último corte), coração, traqueia, aorta e esterno presentes.

    python -m bench.recon3d_gt.fetch --n 16
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import zipfile
from pathlib import Path

import numpy as np

REPO = "datasets/YongchengYAO/TotalSegmentator-CT-Lite"
OUT = Path(__file__).resolve().parents[3] / "data" / "bench" / "recon3d_gt"
LUNG = (10, 11, 12, 13, 14)
NEED = {"heart": 51, "aorta": 52, "trachea": 16, "sternum": 116}


def _zip(fs, name):
    return zipfile.ZipFile(fs.open(f"{REPO}/{name}", "rb", block_size=1 << 20))


def candidates(meta: Path) -> list[dict]:
    rows = list(csv.DictReader(open(meta, encoding="utf-8-sig"), delimiter=";"))
    ok = [r for r in rows if r["split"] in ("test", "val") and ("thorax" in r["study_type"] or "chest" in r["study_type"]
                                                               or "thx" in r["study_type"] or "whole body" in r["study_type"])]
    ok.sort(key=lambda r: (r["split"] != "test", r["image_id"]))
    return ok


def check_mask(arr: np.ndarray) -> tuple[bool, str]:
    lung = np.isin(arr, LUNG)
    if not lung.any():
        return False, "sem pulmão"
    zs = np.where(lung.any((0, 1)))[0]
    if zs.min() == 0 or zs.max() == arr.shape[2] - 1:
        return False, "pulmão truncado em z"
    xs = np.where(lung.any((1, 2)))[0]
    ys = np.where(lung.any((0, 2)))[0]
    if xs.min() == 0 or xs.max() == arr.shape[0] - 1 or ys.min() == 0 or ys.max() == arr.shape[1] - 1:
        return False, "pulmão truncado no plano axial"
    for k, v in NEED.items():
        if (arr == v).sum() < 50:
            return False, f"sem {k}"
    return True, "ok"


def main():
    import nibabel as nib
    from huggingface_hub import HfFileSystem
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=16)
    ap.add_argument("--meta", default=str(OUT / "meta.csv"))
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    fs = HfFileSystem()
    meta = Path(args.meta)
    if not meta.exists():
        meta.write_bytes(fs.open(f"{REPO}/meta.csv", "rb").read())
    log_p = OUT / "selection.json"
    log = json.loads(log_p.read_text()) if log_p.exists() else {}
    zm, zi = _zip(fs, "Masks.zip"), _zip(fs, "Images.zip")
    chosen = [k for k, v in log.items() if v["status"] == "ok"]
    for r in candidates(meta):
        if len(chosen) >= args.n:
            break
        cid = r["image_id"]
        if cid in log:
            continue
        mp, ip = OUT / f"{cid}_mask.nii.gz", OUT / f"{cid}_ct.nii.gz"
        if not mp.exists():
            mp.write_bytes(zm.read(f"Masks/{cid}.nii.gz"))
        img = nib.load(str(mp))
        ok, why = check_mask(np.asarray(img.dataobj, dtype=np.uint8))
        log[cid] = {"status": "ok" if ok else "rejected", "why": why, "split_totalseg": r["split"],
                    "study_type": r["study_type"], "age": r["age"], "sex": r["gender"],
                    "spacing": [float(x) for x in img.header.get_zooms()], "shape": list(img.shape)}
        if ok:
            if not ip.exists():
                ip.write_bytes(zi.read(f"Images/{cid}.nii.gz"))
            chosen.append(cid)
        else:
            mp.unlink(missing_ok=True)
        log_p.write_text(json.dumps(log, indent=1, ensure_ascii=False))
        print(cid, log[cid]["status"], why, flush=True)
    print("selecionados:", len(chosen), chosen)


if __name__ == "__main__":
    main()
