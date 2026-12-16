"""Modelos de segmentacao leves (torch). U-Net com encoder MobileNetV3-Large / EfficientNet-Lite0 via
segmentation_models_pytorch (so no treino; a inferencia roda o ONNX sem torch) ou U-Net minima propria (fumaca/offline).
Entrada 1 canal (HxW em [0,1]); saida N canais de LOGITS (a sigmoid entra no wrapper de export)."""
from __future__ import annotations

ARCHS = {"unet-mnv3": "tu-mobilenetv3_large_100", "unet-effnet-lite": "tu-tf_efficientnet_lite0"}


def tiny_unet(n_out: int, base: int = 8):
    import torch
    from torch import nn

    def blk(i, o):
        return nn.Sequential(nn.Conv2d(i, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True),
                             nn.Conv2d(o, o, 3, padding=1, bias=False), nn.BatchNorm2d(o), nn.ReLU(inplace=True))

    class TinyUNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.e1, self.e2, self.e3 = blk(1, base), blk(base, base * 2), blk(base * 2, base * 4)
            self.pool = nn.MaxPool2d(2)
            self.up2 = nn.Upsample(scale_factor=2, mode="nearest")
            self.d2, self.d1 = blk(base * 6, base * 2), blk(base * 3, base)
            self.out = nn.Conv2d(base, n_out, 1)

        def forward(self, x):
            e1 = self.e1(x)
            e2 = self.e2(self.pool(e1))
            e3 = self.e3(self.pool(e2))
            d2 = self.d2(torch.cat([self.up2(e3), e2], 1))
            d1 = self.d1(torch.cat([self.up2(d2), e1], 1))
            return self.out(d1)

    return TinyUNet()


def build_model(arch: str, n_out: int, encoder_weights=None):
    """arch: unet-mnv3 | unet-effnet-lite | tiny. encoder_weights: 'imagenet' (baixa pesos do timm/HF) ou None."""
    if arch == "tiny":
        return tiny_unet(n_out)
    if arch not in ARCHS:
        raise ValueError(f"arch desconhecida: {arch} (use {list(ARCHS)} ou 'tiny')")
    try:
        import segmentation_models_pytorch as smp
    except Exception as e:  # pragma: no cover
        raise ImportError("instale segmentation-models-pytorch (pip install segmentation-models-pytorch)") from e
    return smp.Unet(ARCHS[arch], encoder_weights=encoder_weights, in_channels=1, classes=n_out,
                    decoder_channels=(128, 64, 32, 16, 16), activation=None)


def n_params(model) -> int:
    return int(sum(p.numel() for p in model.parameters()))


class WithSigmoid:  # pragma: no cover - definida dinamicamente em export para nao importar torch aqui
    pass
