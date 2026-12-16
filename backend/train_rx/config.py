"""Canais, mapeamentos de datasets e configuracao de treino (fonte unica para treino, export e app/rx/seg_onnx.py)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Optional

# --------------------------------------------------------------------------- canais de saida (sigmoid, sobrepostos)
# Convencao de lado = a do app: esquerda da IMAGEM = direita do paciente; "right_*" = direita do paciente.
FRONTAL_OPEN = ["right_lung", "left_lung", "heart", "right_clavicle", "left_clavicle"]
FRONTAL_NC = FRONTAL_OPEN + ["trachea", "aorta", "spine", "diaphragm"]
PERFIL = ["heart", "spine", "sternum", "trachea", "aorta", "lung_field", "diaphragm"]

# flip horizontal no frontal troca estes pares (no perfil o flip e livre)
FLIP_SWAP = {"right_lung": "left_lung", "left_lung": "right_lung",
             "right_clavicle": "left_clavicle", "left_clavicle": "right_clavicle"}

# --------------------------------------------------------------------------- presets de estruturas
# "basico" = alvos originais; "estendido" = + tudo o que o PAX-Ray++/CXAS (mesmas 159 classes) fornece e mapeia para o app.
EXTRA = {
    "frontal-nc": ["aorta_arch", "aorta_ascending", "aorta_descending", "tracheal_bifurcation", "pulmonary_artery",
                   "cardiomediastinum", "esophagus", "sternum", "ribs_left", "ribs_right", "left_scapula", "right_scapula",
                   "left_diaphragm", "right_diaphragm"],
    "perfil": ["aorta_arch", "aorta_ascending", "aorta_descending", "tracheal_bifurcation", "pulmonary_artery",
               "cardiomediastinum", "esophagus", "thoracic_spine", "ribs"],
}
PRESETS = ("basico", "estendido")

# chave nossa -> regex (sobre `name` de labels.csv do PAX-Ray++/Zenodo 23627483; classes identicas as do CXAS).
# Classes finas sao FUNDIDAS (uniao) quando o regex casa varias (costelas por lado; aorta total ja e a uniao no dataset).
_RIB = r"(?:anterior |posterior )?\d+(?:st|nd|rd|th) rib"
PAX_NAMES = {
    "right_lung": r"right lung", "left_lung": r"left lung", "lung_field": r"lung", "heart": r"heart",
    "right_clavicle": r"clavicle right", "left_clavicle": r"clavicle left",
    "trachea": r"trachea", "tracheal_bifurcation": r"tracheal bifurcation",
    "aorta": r"aorta", "aorta_arch": r"aortic arch", "aorta_ascending": r"ascending aorta",
    "aorta_descending": r"descending aorta", "pulmonary_artery": r"pulmonary artery",
    "spine": r"spine", "thoracic_spine": r"thoracic spine", "sternum": r"sternum",
    "diaphragm": r"diaphragm", "left_diaphragm": r"left hemidiaphragm", "right_diaphragm": r"right hemidiaphragm",
    "cardiomediastinum": r"cardiomediastinum", "esophagus": r"esophagus",
    "left_scapula": r"scapula left", "right_scapula": r"scapula right",
    "ribs_left": _RIB + r" left", "ribs_right": _RIB + r" right", "ribs": _RIB + r"|12th rib",
}
# o que NAO existe nas classes do PAX-Ray++/CXAS (nao e treinavel aqui) e de onde viria
UNAVAILABLE = {
    "main_bronchi": "sem classe propria no PAX-Ray++/CXAS (so 'tracheal bifurcation')",
    "carina_point": "ponto: vem do LandmarkDetector do CXAS (cmseibold/cxr-landmarks), nao desta segmentacao; a regiao 'tracheal_bifurcation' e o substituto",
    "hilum": "sem mascara no PAX-Ray++; so landmarks do CXAS (PSPNet ChestX-Det tem 'hilus' no frontal)",
    "pulmonary_vessels": "so 'pulmonary artery' (tronco/centrais) e veia cava inferior; vasos perifericos nao tem rotulo",
    "humerus": "classe existe no label_mapper do CXAS mas nao e uma das 159 do PAX-Ray++ usadas no treino",
}
RELIABLE_MIN_DICE = 0.5   # Dice de validacao < 0,5 -> "nao confiavel": o backend nao mostra por padrao


def channels_for(task: str, preset: str = "basico") -> list[str]:
    base = list(TASKS[task])
    if preset == "basico":
        return base
    if preset != "estendido":
        raise ValueError(f"preset desconhecido: {preset} (use {PRESETS})")
    return base + [c for c in EXTRA.get(task, []) if c not in base]


# canais por tarefa
TASKS = {
    "frontal-open": FRONTAL_OPEN,
    "frontal-nc": FRONTAL_NC,
    "perfil": PERFIL,
}
ONNX_NAMES = {"frontal-open": "medlens_rx_frontal.onnx", "frontal-nc": "medlens_rx_frontal.onnx",
              "perfil": "medlens_rx_perfil.onnx"}

# pre-processamento (ver preprocess.py; mesmo codigo no treino e em app/rx/seg_onnx.py)
PREPROCESS = {"autocrop": True, "resize": "bilinear, sem preservar proporcao", "norm": "percentis 0,5-99,5 -> [0,1]",
              "p_lo": 0.5, "p_hi": 99.5}

DISCLAIMER = ("Modelo treinado em ADULTOS. NAO validado em criancas: nao usar em pediatria. Ferramenta de apoio/ensino, "
              "nao e dispositivo medico; nao usar para decisao clinica.")


@dataclass
class RunConfig:
    task: str = "frontal-nc"             # frontal-open | frontal-nc | perfil
    preset: str = "basico"               # basico | estendido (ver EXTRA; frontal-open so tem basico)
    notebook: str = "MedLens_RX_01_segmentacao_frontal"
    arch: str = "unet-mnv3"              # unet-mnv3 | unet-effnet-lite | tiny
    encoder_weights: Optional[str] = "imagenet"   # None em fumaca/offline
    img_size: int = 512
    epochs: int = 60
    batch_size: int = 16
    lr: float = 1e-3
    weight_decay: float = 1e-4
    warmup_epochs: int = 2
    num_workers: int = 2
    amp: bool = True
    seed: int = 0
    smoke: bool = False
    # dados
    use_jsrt: bool = True
    use_montgomery: bool = True
    use_shenzhen: bool = True
    use_paxray: bool = True
    paxray_max_volumes: int = 2500       # volumes de treino/val do PAX-Ray++ (cada um tem 1 frontal + 1 perfil)
    val_fraction_pct: int = 15           # % dos pacientes do DEV que vao para validacao (hash)
    real_weight: float = 3.0             # peso extra de perda para rotulos manuais (JSRT/Montgomery/Shenzhen)
    # aumentos
    aug_strength: float = 1.0
    p_invert: float = 0.1
    # saidas
    run_root: str = ""                   # preenchido por colab.run_dir()
    extra: dict = field(default_factory=dict)

    @property
    def channels(self) -> list[str]:
        return channels_for(self.task, self.preset)

    def to_dict(self) -> dict:
        return asdict(self)


def smoke_config(task: str, run_root: str, notebook: str = "smoke", preset: str = "basico") -> RunConfig:
    """Fumaca: CPU, dados sinteticos, 1-2 epocas, imagem pequena (< 3 min incl. export + paridade)."""
    return RunConfig(task=task, preset=preset, notebook=notebook, arch="unet-mnv3", encoder_weights=None, img_size=128, epochs=2,
                     batch_size=4, num_workers=0, amp=False, smoke=True, warmup_epochs=0, run_root=run_root,
                     use_jsrt=False, use_montgomery=False, use_shenzhen=False, use_paxray=False)
