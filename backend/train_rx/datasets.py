"""Dados: coletores publicos (Colab), splits congelados (bench/splits.py), cache compacto e amostras sinteticas.

Regras (plano R6 §1): treino/validacao saem do DEV; teste so no fim e 1 vez; IU e PAX-Ray++ teste local nunca entram;
nenhum dado de paciente sobe ao Colab (so datasets publicos baixados la dentro). Este modulo nao importa torch.

Cache (`.npz`): images uint8 (N,S,S) crua (autocrop+resize, sem normalizar), masks bit-empacotadas (N,C,S*S/8),
labeled bool (N,C), ids, source, split ('train'|'val'|'test'), real bool (rotulo manual).
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import numpy as np
from PIL import Image

from .config import PAX_NAMES, TASKS, channels_for
from .preprocess import autocrop, resize_f32, resize_mask, to_gray_u8

MANUAL_SOURCES = ("jsrt_masks", "montgomery", "shenzhen")
LICENSES = {
    "jsrt_masks": "SCR/JSRT: masks CC BY 4.0 (Zenodo 7056076); JSRT images free for research (JSRT). Pesquisa.",
    "montgomery": "NLM Montgomery (pesquisa; nao redistribuir); mascaras coracao/clavicula CC BY 4.0 (Zenodo 8108809).",
    "shenzhen": "NLM Shenzhen (pesquisa); mascaras Stirenko CC BY-NC-SA 4.0 (NAO COMERCIAL).",
    "paxray_trainval": "PAX-Ray++ CC BY-NC 4.0 (NAO COMERCIAL; imagens sinteticas de TC, pseudo-rotulos).",
    "synthetic": "fantomas sinteticos de teste (sem valor clinico)",
}


# --------------------------------------------------------------------------- splits
def _splits():
    """bench.splits do repositorio (backend/ no sys.path). Nao reimplementar o hash."""
    from bench import splits as S  # noqa: WPS433
    return S


def patient_key(source: str, rid: str) -> str:
    S = _splits()
    cfg = S.load_splits()["sources"].get(source, {})
    rx = cfg.get("patient_key_regex")
    if rx:
        m = re.match(rx, rid)
        if m:
            return m.group(1)
    return rid


def inner_split(source: str, rid: str, val_pct: int = 15, key: Optional[str] = None) -> str:
    """'train' | 'val' | 'test'. test = particao teste congelada (splits.json) -> nunca treina/valida.
    Dentro do dev: hash do paciente (md5, mesma funcao de bench.splits) com sal 'val|'."""
    S = _splits()
    if source in S.load_splits()["sources"]:
        if S.split_of(source, rid) == "test":
            return "test"
    k = key or patient_key(source, rid)
    return "val" if S.hash_bucket("val|" + k) < val_pct else "train"


def assert_no_leak(ids_by_split: dict[str, Iterable[tuple]]) -> None:
    """ids_by_split: {'train': [(source, id[, grupo])], 'val': [...]}. Falha se um id de TESTE congelado estiver em
    treino/val, ou se treino e val compartilharem paciente (grupo; padrao = chave de paciente do splits.json)."""
    S = _splits()
    reg = S.load_splits()["sources"]
    tv = list(ids_by_split.get("train", [])) + list(ids_by_split.get("val", []))
    for src, rid, *_ in tv:
        if src in reg and reg[src]["method"] != "dev_only" and S.split_of(src, rid) == "test":
            raise AssertionError(f"VAZAMENTO: {src}/{rid} e do TESTE congelado e esta em treino/val")
    def keys(rows):
        return {(r[0], (r[2] if len(r) > 2 else patient_key(r[0], r[1]))) for r in rows}
    tr, va = keys(ids_by_split.get("train", [])), keys(ids_by_split.get("val", []))
    both = tr & va
    if both:
        raise AssertionError(f"VAZAMENTO: {len(both)} pacientes em treino e validacao (ex.: {sorted(both)[:3]})")


# --------------------------------------------------------------------------- cache
@dataclass
class Cache:
    images: np.ndarray            # (N,S,S) uint8
    masks_packed: np.ndarray      # (N,C,S*S//8) uint8
    labeled: np.ndarray           # (N,C) bool
    ids: np.ndarray               # (N,) str
    source: np.ndarray            # (N,) str
    split: np.ndarray             # (N,) str
    real: np.ndarray              # (N,) bool
    group: np.ndarray             # (N,) str  chave do paciente (treino e val nunca compartilham)
    channels: list[str] = field(default_factory=list)
    size: int = 512

    def __len__(self) -> int:
        return len(self.ids)

    def masks(self, i: int) -> np.ndarray:
        S = self.size
        return np.unpackbits(self.masks_packed[i], axis=-1)[:, : S * S].reshape(len(self.channels), S, S)

    def select(self, split: str) -> np.ndarray:
        return np.nonzero(self.split == split)[0]

    def save(self, path: Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, images=self.images, masks_packed=self.masks_packed, labeled=self.labeled,
                            ids=self.ids, source=self.source, split=self.split, real=self.real, group=self.group,
                            channels=np.array(self.channels), size=np.array(self.size))

    @staticmethod
    def load(path: Path) -> "Cache":
        z = np.load(path, allow_pickle=False)
        return Cache(z["images"], z["masks_packed"], z["labeled"], z["ids"], z["source"], z["split"], z["real"],
                     z["group"], [str(c) for c in z["channels"]], int(z["size"]))

    @staticmethod
    def concat(parts: list["Cache"]) -> "Cache":
        parts = [p for p in parts if len(p)]
        if not parts:
            raise ValueError("nenhum dado")
        return Cache(*(np.concatenate([getattr(p, f) for p in parts]) for f in
                       ("images", "masks_packed", "labeled", "ids", "source", "split", "real", "group")),
                     parts[0].channels, parts[0].size)


def to_cached(img, masks: dict[str, np.ndarray], channels: list[str], size: int, crop: bool = True):
    """(imagem qualquer, {canal: mascara}) -> (uint8 SxS, uint8 (C,S,S), labeled (C,)). Mascaras ausentes = nao rotuladas.
    O MESMO autocrop e aplicado a imagem e as mascaras (mascara de outro tamanho e reamostrada para a imagem antes)."""
    g = to_gray_u8(img)
    H, W = g.shape
    y0, x0, h, w = 0, 0, H, W
    if crop:
        g2, (y0, x0) = autocrop(g)
        h, w = g2.shape
        g = g2
    im = np.clip(np.rint(resize_f32(g.astype(np.float32), size)), 0, 255).astype(np.uint8)
    mk = np.zeros((len(channels), size, size), np.uint8)
    lab = np.zeros(len(channels), bool)
    for ci, ch in enumerate(channels):
        m = masks.get(ch)
        if m is None:
            continue
        m = np.asarray(m) > 0
        if m.shape != (H, W):
            m = resize_mask(m, (H, W))
        mk[ci] = resize_mask(m[y0:y0 + h, x0:x0 + w], (size, size)).astype(np.uint8)
        lab[ci] = True
    return im, mk, lab


class CacheBuilder:
    def __init__(self, channels: list[str], size: int = 512):
        self.channels, self.size = channels, size
        self._im, self._mk, self._lab = [], [], []
        self._ids, self._src, self._split, self._real, self._grp = [], [], [], [], []

    def add(self, rid: str, source: str, split: str, img, masks: dict, real: bool, crop: bool = True,
            group: Optional[str] = None) -> None:
        im, mk, lab = to_cached(img, masks, self.channels, self.size, crop)
        if not lab.any():
            return
        self._im.append(im)
        self._mk.append(np.packbits(mk.reshape(len(self.channels), -1), axis=-1))
        self._lab.append(lab)
        self._ids.append(rid)
        self._src.append(source)
        self._split.append(split)
        self._real.append(real)
        self._grp.append(group if group is not None else (patient_key(source, rid) if source != "synthetic" else rid))

    def build(self) -> Cache:
        S, C = self.size, len(self.channels)
        n = len(self._ids)
        return Cache(np.stack(self._im) if n else np.zeros((0, S, S), np.uint8),
                     np.stack(self._mk) if n else np.zeros((0, C, S * S // 8), np.uint8),
                     np.stack(self._lab) if n else np.zeros((0, C), bool),
                     np.array(self._ids, dtype=str), np.array(self._src, dtype=str),
                     np.array(self._split, dtype=str), np.array(self._real, dtype=bool),
                     np.array(self._grp, dtype=str), self.channels, S)


# --------------------------------------------------------------------------- sintetico (fumaca)
def synthetic_cache(task: str, size: int, n_train: int = 8, n_val: int = 4, n_test: int = 2, seed: int = 0,
                    preset: str = "basico") -> Cache:
    from .synthetic import make_samples
    ch = channels_for(task, preset)
    b = CacheBuilder(ch, size)
    for split, n, off in (("train", n_train, 0), ("val", n_val, 1000), ("test", n_test, 2000)):
        for rid, img, m in make_samples(task, n, size, seed + off, channels=ch):
            b.add(f"{rid}_{split}", "synthetic", split, (img * 255).astype(np.uint8), m, real=False, crop=False)
    return b.build()


# --------------------------------------------------------------------------- manifestos locais (JSRT/Montgomery/Shenzhen)
def _age_years(source: str, rec: dict, readings: dict[str, str]) -> Optional[float]:
    if source == "montgomery":
        m = re.search(r"Age:\s*0*(\d+)\s*Y", rec.get("caption", ""))
        return float(m.group(1)) if m else None
    if source == "shenzhen":
        txt = readings.get(rec["id"], "")
        m = re.search(r"(male|female|femal)\W*(\d+)\s*(yrs|yr|years|year|months|month|mo|days|day|d)?", txt, re.I)
        if not m:
            return None
        n = int(m.group(2))
        u = (m.group(3) or "yrs").lower()
        return n / 12.0 if u.startswith("mo") else (0.0 if u.startswith("d") else float(n))
    return None


def _shenzhen_readings(root: Path) -> dict[str, str]:
    rd: dict[str, str] = {}
    for z in (root / "shenzhen" / "raw").glob("*reading*.zip"):
        zf = zipfile.ZipFile(z)
        for n in zf.namelist():
            if n.endswith(".txt") and "CHN" in n:
                rd[n.split("/")[-1][:-4]] = zf.read(n).decode("utf8", "replace")
    return rd


# registro-> canais (chave no manifesto). Shenzhen: imagem-esquerda = direita do paciente.
MANIFEST_MAP = {
    "jsrt_masks": {c: c for c in ("right_lung", "left_lung", "heart", "right_clavicle", "left_clavicle")},
    "montgomery": {c: c for c in ("right_lung", "left_lung", "heart", "right_clavicle", "left_clavicle")},
    "shenzhen": {"right_lung": "lung_image_left", "left_lung": "lung_image_right"},
}


def manifest_cache(root: Path, source: str, channels: list[str], size: int, val_pct: int = 15,
                   adults_only: bool = True, limit: Optional[int] = None) -> tuple[Cache, dict]:
    """Le <root>/<source>/manifest.jsonl (formato do coletor). Devolve (cache, info{n, excluidos menores})."""
    base = Path(root) / source
    rows = [json.loads(l) for l in open(base / "manifest.jsonl")]
    rows.sort(key=lambda r: r["id"])
    if limit:
        rows = rows[:limit]
    readings = _shenzhen_readings(Path(root)) if source == "shenzhen" else {}
    b = CacheBuilder(channels, size)
    minors = 0
    for r in rows:
        if source in ("montgomery", "shenzhen") and adults_only:
            a = _age_years(source, r, readings)
            if a is not None and a < 18:
                minors += 1
                continue
        split = inner_split(source, r["id"], val_pct)
        masks = {}
        for ch in channels:
            key = MANIFEST_MAP.get(source, {}).get(ch)
            p = r["extra"]["masks"].get(key) if key else None
            if p:
                masks[ch] = np.asarray(Image.open(base / p)) > 127
        if not masks:
            continue
        b.add(r["id"], source, split, np.asarray(Image.open(base / r["path"]).convert("L")), masks, real=True)
    return b.build(), {"source": source, "n_rows": len(rows), "minors_excluded": minors, "license": LICENSES[source]}


# --------------------------------------------------------------------------- PAX-Ray++ (Zenodo 23627483)
def paxray_volumes(raw: Path, split: str = "train_val") -> list[dict]:
    rows = [r for r in csv.DictReader(open(raw / "metadata.csv")) if r.get("status") == "released" and r["split"] == split]
    return sorted(rows, key=lambda r: r["volume_id"])


def pax_channel_map(labels_csv: Path, view: str, channels: list[str]) -> dict[str, list[int]]:
    """Resolve cada canal nosso em indices de labels.csv (regex sobre o nome; so classes definidas na vista).
    Varios indices = uniao (fundir classes finas, ex.: costelas por lado). Canal sem classe -> erro explicito."""
    rows = list(csv.DictReader(open(labels_csv)))
    col = "in_lateral" if view == "lateral" else "in_frontal"
    out: dict[str, list[int]] = {}
    for ch in channels:
        rx = re.compile(r"^(?:" + PAX_NAMES[ch] + r")$", re.I)
        idx = [int(r["channel"]) for r in rows if rx.match(r["name"].strip()) and r.get(col) == "1"]
        if not idx:
            raise KeyError(f"canal {ch!r} sem classe do PAX-Ray++ na vista {view} (regex {PAX_NAMES[ch]!r})")
        out[ch] = idx
    return out


def paxray_cache(raw: Path, task: str, size: int, max_volumes: int, seed: int = 0, val_pct: int = 15,
                 split_name: str = "train_val", fixed_split: Optional[str] = None,
                 log=print, preset: str = "basico") -> tuple[Cache, dict]:
    """Extrai imagens (paxray_images.tar.gz) + canais do `paxray_labels.zip` (npy densos 159x512x512 bool).
    split_name 'train_val' (treino+val por hash do paciente) ou 'test' (so avaliacao final; fixed_split='test')."""
    view = "lateral" if task == "perfil" else "frontal"
    channels = channels_for(task, preset)
    cmap = pax_channel_map(raw / "labels.csv", view, channels)
    vols = paxray_volumes(raw, split_name)
    if split_name == "test" and max_volumes:        # mesma regra do coletor local (passo regular sobre ids ordenados)
        step = max(1, len(vols) // max_volumes)
        vols = vols[::step][:max_volumes]
    elif max_volumes and len(vols) > max_volumes:
        rng = np.random.default_rng(seed)
        vols = [vols[i] for i in sorted(rng.choice(len(vols), max_volumes, replace=False))]
    want = {f"{v['volume_id']}_{view}": v for v in vols}
    zf = zipfile.ZipFile(raw / "paxray_labels.zip")
    names = set(zf.namelist())
    b = CacheBuilder(channels, size)
    seen = 0
    with tarfile.open(raw / "paxray_images.tar.gz") as tf:
        for member in tf:
            nm = Path(member.name).name
            stem = nm[:-4] if nm.endswith(".png") else nm
            if not member.isfile() or stem not in want:
                continue
            key = f"labels/{stem}.npy"
            if key not in names:
                continue
            v = want[stem]
            img = np.asarray(Image.open(io.BytesIO(tf.extractfile(member).read())).convert("L"))
            lab = np.load(io.BytesIO(zf.read(key)))
            masks = {ch: (lab[idx[0]] if len(idx) == 1 else lab[idx].any(0)) for ch, idx in cmap.items()}
            split = fixed_split or inner_split("paxray_trainval", stem, val_pct, key=v["patient_key"])
            b.add(stem, "paxray_trainval" if split_name == "train_val" else "paxray_test", split, img, masks,
                  real=False, crop=False, group=v["patient_key"])
            seen += 1
            if seen % 200 == 0:
                log(f"  PAX-Ray++ {view}: {seen}/{len(want)}")
            if seen >= len(want):
                break
    return b.build(), {"source": "paxray_trainval" if split_name == "train_val" else "paxray_test", "view": view,
                      "n_volumes_selected": len(want), "n_loaded": seen, "license": LICENSES["paxray_trainval"],
                      "official_split": split_name}


def paxray_patient_keys(raw: Path, ids: Iterable[str]) -> dict[str, str]:
    vols = {r["volume_id"]: r["patient_key"] for r in csv.DictReader(open(raw / "metadata.csv"))}
    return {i: vols.get(re.sub(r"_(frontal|lateral)$", "", i), i) for i in ids}


# --------------------------------------------------------------------------- convencao de lado
def check_side_convention(cache: Cache, n: int = 40) -> dict:
    """No frontal, a direita do paciente deve estar na ESQUERDA da imagem. Devolve fracao de acertos por fonte."""
    if "right_lung" not in cache.channels or "left_lung" not in cache.channels:
        return {}
    ri, li = cache.channels.index("right_lung"), cache.channels.index("left_lung")
    out: dict[str, list[bool]] = {}
    for i in range(min(len(cache), n * 8)):
        if not (cache.labeled[i, ri] and cache.labeled[i, li]):
            continue
        m = cache.masks(i)
        if not (m[ri].any() and m[li].any()):
            continue
        cr = np.nonzero(m[ri].any(0))[0].mean()
        cl = np.nonzero(m[li].any(0))[0].mean()
        out.setdefault(str(cache.source[i]), []).append(bool(cr < cl))
    return {k: round(float(np.mean(v)), 3) for k, v in out.items() if len(v) >= 3}


# --------------------------------------------------------------------------- downloads (so Colab / maquina de treino)
def md5_of(path: Path, block: int = 1 << 22) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def _curl(url: str, dest: Path, ua: str = "MedLens-research/0.1 (non-commercial medical education research)") -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    rc = subprocess.call(["curl", "-sS", "-L", "-C", "-", "--retry", "5", "--retry-delay", "5", "-A", ua,
                          "-o", str(dest), url])
    return rc == 0


def fetch_public(root: Path, which: Iterable[str], log=print) -> dict:
    """Baixa/monta os datasets publicos escolhidos em <root>/<source>/ com os coletores do repositorio
    (backend/medlens_data/collectors/rx_masks.py). Hosts oficiais: zenodo.org e openi.nlm.nih.gov. Sem segredos.
    which: subconjunto de {'jsrt','montgomery','shenzhen','paxray'}. Devolve info (tamanhos/md5 do PAX-Ray++)."""
    os.environ["MEDLENS_DATASETS"] = str(root)
    from medlens_data.collectors import rx_masks as R  # DATA_ROOT le MEDLENS_DATASETS na importacao
    root = Path(root)
    info: dict = {}
    which = set(which)
    if "jsrt" in which and not (root / "jsrt_masks" / "manifest.jsonl").exists():
        log("JSRT/SCR (Zenodo 7056076, CC BY 4.0) ...")
        bad = R.fetch_zenodo("7056076", ["jpg.zip", "points.zip"], root / "jsrt_masks" / "raw")
        info["jsrt_failed"] = bad
        R.build_jsrt(root / "jsrt_masks" / "raw")
    if "montgomery" in which and not (root / "montgomery" / "manifest.jsonl").exists():
        log("Montgomery (NLM) + mascaras coracao/clavicula (Zenodo 8108809, CC BY 4.0) ...")
        raw = root / "montgomery" / "raw"
        zp = raw / "NLM-MontgomeryCXRSet.zip"
        if not zp.exists():
            _curl("https://openi.nlm.nih.gov/imgs/collections/NLM-MontgomeryCXRSet.zip", zp)
        info["montgomery_failed"] = R.fetch_zenodo("8108809", ["masksheart.zip", "masksclavicles.zip"], raw)
        R.build_montgomery(zp, raw)
    if "shenzhen" in which and not (root / "shenzhen" / "manifest.jsonl").exists():
        log("Shenzhen (NLM) + mascaras de pulmao (Zenodo 14059288; CC BY-NC-SA, nao comercial) ...")
        raw = root / "shenzhen" / "raw"
        keys = ["train_masks-20241109T084824Z-001.zip", "train_reading-20241109T084854Z-001.zip",
                "validation_reading-20241109T085527Z-001.zip"]
        info["shenzhen_failed"] = R.fetch_zenodo("14059288", keys, raw)
        R.fetch_shenzhen_images(raw, raw / "images_ds")
        R.build_shenzhen(raw, raw / "images_ds")
    if "paxray" in which:
        log("PAX-Ray++ (Zenodo 23627483, CC BY-NC 4.0; ~3,2 GB) ...")
        raw = root / "rx_masks_other" / "paxrayplusplus_raw"
        keys = ["MD5SUMS", "metadata.csv", "labels.csv", "ATTRIBUTION.txt", "paxray_images.tar.gz", "paxray_labels.zip"]
        info["paxray_failed"] = R.fetch_zenodo("23627483", keys, raw)
        sums = {}
        if (raw / "MD5SUMS").exists():
            for line in (raw / "MD5SUMS").read_text().splitlines():
                parts = line.split()
                if len(parts) == 2:
                    sums[parts[1].lstrip("*")] = parts[0]
        bad = []
        for k, want in sums.items():
            p = raw / k
            if p.exists() and k in keys and md5_of(p) != want:
                bad.append(k)
        info["paxray_md5_bad"] = bad
        if bad:
            raise RuntimeError(f"MD5 invalido no PAX-Ray++: {bad} (apague e baixe de novo)")
        info["paxray_raw"] = str(raw)
    return info
