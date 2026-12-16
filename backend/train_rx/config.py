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

# canais do PAX-Ray++ (labels.csv do Zenodo 23627483) -> nossos canais
PAX_FRONTAL = {"right_lung": 135, "left_lung": 136, "heart": 121, "right_clavicle": 32, "left_clavicle": 31,
               "trachea": 154, "aorta": 127, "spine": 0, "diaphragm": 105}
PAX_PERFIL = {"heart": 121, "spine": 0, "sternum": 29, "trachea": 154, "aorta": 127, "lung_field": 134,
              "diaphragm": 105}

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
        return list(TASKS[self.task])

    def to_dict(self) -> dict:
        return asdict(self)


def smoke_config(task: str, run_root: str, notebook: str = "smoke") -> RunConfig:
    """Fumaca: CPU, dados sinteticos, 1-2 epocas, imagem pequena (< 3 min incl. export + paridade)."""
    return RunConfig(task=task, notebook=notebook, arch="unet-mnv3", encoder_weights=None, img_size=128, epochs=2,
                     batch_size=4, num_workers=0, amp=False, smoke=True, warmup_epochs=0, run_root=run_root,
                     use_jsrt=False, use_montgomery=False, use_shenzhen=False, use_paxray=False)
