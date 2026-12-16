"""Gera o template torácico (voxelizado) a partir do BodyParts3D (CC BY-SA 2.1 JP).

Uso:  python backend/proto/build_bp3d_template.py <dir stl do BodyParts3D> [saida.npz]
  <dir stl> = .../assets/BodyParts3D_data/stl  (clone de Kevin-Mattheus-Moerman/BodyParts3D, versão 3.0, macho adulto)

Saída: npz com, por estrutura, um volume bool (nz, nx, na) em voxel de 2 mm:
  eixo 0 = cranio-caudal (índice cresce para BAIXO, como linhas de imagem)
  eixo 1 = látero-lateral (índice cresce para a ESQUERDA do paciente, como colunas da PA)
  eixo 2 = antero-posterior (índice cresce para a FRENTE)
Atribuição obrigatória ao redistribuir o npz: "BodyParts3D, (c) The Database Center for Life Science,
licensed under CC Attribution-Share Alike 2.1 Japan". O npz é obra derivada (CC BY-SA): não misturar em pacotes
com licença incompatível.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import numpy as np
import trimesh
from scipy import ndimage as ndi

VOX = 2.0
# caixa canônica em mm do BodyParts3D: x (+esq), y (-anterior), z (+cranial)
X0, X1 = -190.0, 190.0
Y0, Y1 = -240.0, 40.0
Z0, Z1 = 940.0, 1440.0
SHAPE = (int((Z1 - Z0) / VOX), int((X1 - X0) / VOX), int((Y1 - Y0) / VOX))

LUNG_R = [7333, 7383, 7337]
LUNG_L = [7370, 7371]
AORTA = [3736, 3768, 3784]
STERNUM = [7486, 7487, 7488]
VERT = [12521, 12522, 12523, 12524, 12525, 9165, 9187, 9209, 9248, 9922, 9945, 9968, 9991, 10014, 10037, 10059,
        10081, 13072, 13073, 13074, 13075, 13076]
RIBS_R = [7857, 7882, 7909, 7957, 8066, 8175, 8229, 8283, 8364, 8445, 8531, 8533]
RIBS_L = [7987, 8012, 8039, 8148, 8093, 8202, 8256, 8310, 8391, 8472, 8532, 8534]
CART_R = [7875, 7886, 7913, 7976, 8070, 8194, 8248]
CART_L = [8005, 8031, 8058, 8167, 8112, 8221, 8275]

GROUPS = {
    "right_lung": LUNG_R, "left_lung": LUNG_L, "heart": [7274], "trachea": [7394], "aorta": AORTA,
    "spine": VERT, "sternum": STERNUM, "ribs_right": RIBS_R + CART_R, "ribs_left": RIBS_L + CART_L,
    "right_clavicle": [13322], "left_clavicle": [13323], "right_scapula": [13395], "left_scapula": [13396],
    "esophagus": [7131], "svc": [4720],
}


def _vox(mesh: trimesh.Trimesh) -> np.ndarray:
    out = np.zeros(SHAPE, bool)
    v = mesh.voxelized(VOX)
    try:
        v = v.fill()
    except Exception:
        pass
    m = v.matrix
    org = v.transform[:3, 3]            # canto mínimo (x,y,z) mm
    # índice no template: i_z = (Z1 - z)/VOX, i_x = (x - X0)/VOX, i_a = (Y1 - y)/VOX ... a cresce p/ frente (y negativo)
    ix0 = int(round((org[0] - X0) / VOX))
    # y -> a: a = (Y1 - y)/VOX decresce com y; usamos flip
    nx, ny, nz = m.shape
    mm = m.transpose(2, 0, 1)[::-1, :, ::-1]   # (z desc, x asc, y desc)
    iz0 = int(round((Z1 - (org[2] + nz * VOX)) / VOX))
    ia0 = int(round((Y1 - (org[1] + ny * VOX)) / VOX))
    z_s, x_s, a_s = max(iz0, 0), max(ix0, 0), max(ia0, 0)
    sl = mm[z_s - iz0:, x_s - ix0:, a_s - ia0:]
    sl = sl[:SHAPE[0] - z_s, :SHAPE[1] - x_s, :SHAPE[2] - a_s]
    out[z_s:z_s + sl.shape[0], x_s:x_s + sl.shape[1], a_s:a_s + sl.shape[2]] = sl
    return out


def build(stl_dir: Path) -> dict[str, np.ndarray]:
    res = {}
    for key, ids in GROUPS.items():
        acc = np.zeros(SHAPE, bool)
        for i in ids:
            f = stl_dir / f"FMA{i}.stl"
            if not f.exists():
                print("falta", f.name)
                continue
            acc |= _vox(trimesh.load(f))
        mid = int((0 - X0) / VOX)   # alguns FMA de cartilagem costal (7875, 8248) vêm bilaterais: recorta pela linha média
        if key == "ribs_right":
            acc[:, mid:, :] = False
        if key == "ribs_left":
            acc[:, :mid, :] = False
        if key in ("heart", "right_lung", "left_lung"):
            acc = ndi.binary_closing(acc, iterations=2)
            acc = ndi.binary_fill_holes(acc)
        res[key] = acc
        print(key, int(acc.sum() * VOX ** 3 / 1000), "mL")
    return res


if __name__ == "__main__":
    d = Path(sys.argv[1])
    out = Path(sys.argv[2] if len(sys.argv) > 2 else Path(__file__).parent / "data" / "bp3d_thorax_template.npz")
    r = build(d)
    np.savez_compressed(out, **r, _vox=np.array(VOX), _origin=np.array([X0, Y1, Z1]))
    print("ok", out, out.stat().st_size // 1024, "KB")
