"""MedLens train_rx: treino de segmentacao de RX (frontal/perfil) -> ONNX para inferencia em CPU (lote G, plano R6).

Pacote importado pelos notebooks de Colab (`notebooks/MedLens_RX_0*.ipynb`) e testado localmente em modo fumaca.
Importar este pacote nao exige torch: so `models`, `train` e `export` importam torch (preguicoso).
Ferramenta de apoio/ensino; modelos treinados em ADULTOS, nao validados em criancas; nao e dispositivo medico.
"""
__version__ = "0.1.0"
