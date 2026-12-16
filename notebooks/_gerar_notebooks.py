"""Gera os dois notebooks do Colab (mesma base; so muda a tarefa). Uso: python notebooks/_gerar_notebooks.py
Os .ipynb sao versionados SEM saidas. Nao rode treino aqui: so escreve JSON."""
import json
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parent
BRANCH = "claude/ecg-rx-ai-reader-nd20rs"
REPO = "https://github.com/MineiroUaiSo/BookGenApp.git"


def md(s):
    return {"cell_type": "markdown", "id": uuid.uuid4().hex[:8], "metadata": {}, "source": s.strip("\n").splitlines(True)}


def code(s, tag=None):
    md_ = {"tags": [tag]} if tag else {}
    return {"cell_type": "code", "id": uuid.uuid4().hex[:8], "metadata": md_, "execution_count": None, "outputs": [],
            "source": s.strip("\n").splitlines(True)}


def nb(cells):
    return {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                         "language_info": {"name": "python"}, "colab": {"provenance": [], "gpuType": "T4"},
                                         "accelerator": "GPU"}, "nbformat": 4, "nbformat_minor": 5}


COMMON_SETUP = '''
# --- Preparação (não precisa editar): repositório, dependências, ambiente ---------------------------------
import os, sys, subprocess, pathlib, importlib
IN_COLAB = "google.colab" in sys.modules

def _achar_backend():
    p = pathlib.Path.cwd().resolve()
    for q in [p, *p.parents]:
        if (q / "backend" / "train_rx").is_dir():
            return q / "backend"
    return None

BACKEND = _achar_backend()
if BACKEND is None:                                   # Colab: clona a branch do GitHub (repositório público de código)
    if not pathlib.Path("/content/BookGenApp").exists():
        _cmd = ["git", "clone", "--depth", "1", "--branch", BRANCH, REPO_URL, "/content/BookGenApp"]
        if subprocess.run(_cmd).returncode != 0:
            # Repositório privado: crie um token do GitHub (somente leitura) e salve-o nos Secrets do Colab
            # (ícone de chave na barra lateral) com o nome GITHUB_TOKEN. O token nunca é impresso.
            import base64
            from google.colab import userdata
            _tok = userdata.get("GITHUB_TOKEN")
            _hdr = "Authorization: Basic " + base64.b64encode(f"x-access-token:{_tok}".encode()).decode()
            subprocess.check_call(["git", "-c", f"http.extraHeader={_hdr}", *_cmd[1:]],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            del _tok, _hdr
    BACKEND = pathlib.Path("/content/BookGenApp/backend")
REPO_DIR = BACKEND.parent
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))
if IN_COLAB:                                          # dependências fixadas (notebooks/requirements-colab.txt)
    subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "-r", str(REPO_DIR / "notebooks" / "requirements-colab.txt")])
print("repositório:", REPO_DIR)
'''

COMMON_ENV = '''
from train_rx import colab, config, datasets, export, pipeline, train, viz
import json, time, shutil, pathlib

T0 = time.time()
GPU = colab.gpu_info()
print("GPU:", GPU)
if not GPU["cuda"] and not SMOKE:
    print("ATENÇÃO: sem GPU. Menu Ambiente de execução → Alterar tipo de ambiente de execução → T4 GPU. "
          "Sem GPU o treino completo leva dias; use SMOKE = True só para testar.")

DRIVE_ROOT = colab.mount_drive()                       # Colab: monta o Drive. Fora do Colab: pasta local (sem Drive)
RUN = colab.run_dir(DRIVE_ROOT, NOTEBOOK, RUN_DATE)    # .../treinos/<notebook>/<data>/ (retoma a execução inconclusa)
WORK = pathlib.Path(os.environ.get("MEDLENS_WORK", "/content/medlens_work" if IN_COLAB else str(RUN / "work")))
WORK.mkdir(parents=True, exist_ok=True)
print("saídas em:", RUN)
print("dados/caches em:", WORK, "(disco temporário do Colab: some ao fechar a sessão; o Drive guarda só o que importa)")

if SMOKE:
    cfg = config.smoke_config(VARIANT, str(RUN), NOTEBOOK, PRESET)
    cfg.epochs = EPOCHS if EPOCHS <= 3 else 2
    import importlib.util
    if importlib.util.find_spec("segmentation_models_pytorch") is None:
        cfg.arch = "tiny"
else:
    cfg = config.RunConfig(task=VARIANT, preset=PRESET, notebook=NOTEBOOK, arch=ARCH, img_size=IMG_SIZE, epochs=EPOCHS,
                           batch_size=BATCH_SIZE, lr=LR, run_root=str(RUN), seed=SEED, paxray_max_volumes=PAXRAY_MAX_VOLUMES,
                           num_workers=2 if IN_COLAB else 0, use_jsrt=USE_JSRT, use_montgomery=USE_MONTGOMERY,
                           use_shenzhen=USE_SHENZHEN, use_paxray=USE_PAXRAY)
(RUN / "config.json").write_text(json.dumps(cfg.to_dict(), indent=1))
print(json.dumps({k: v for k, v in cfg.to_dict().items() if k in ("task", "preset", "arch", "img_size", "epochs", "batch_size", "smoke")}))
print(f"estruturas ({len(cfg.channels)}):", ", ".join(cfg.channels))
print("sem classe de treino (não disponível):", ", ".join(config.UNAVAILABLE))
'''

DATA = '''
# Baixa SÓ datasets públicos, dos hosts oficiais (zenodo.org, openi.nlm.nih.gov), e monta os splits CONGELADOS
# (backend/bench/splits.json). Nenhum dado de paciente seu entra aqui. Pode demorar (downloads grandes); cacheado.
cache, FONTES, REF_POOL = pipeline.prepare_data(cfg, WORK)
import collections
print("\\nimagens por fonte e partição:")
for f in FONTES:
    print(f"  {f['source']:<18} treino={f['n_train']:>5} val={f['n_val']:>4} teste-reservado={f['n_test_heldout']:>4}  [{f['label_origin']}]")
print("\\nLicenças (leia):")
for f in FONTES:
    print(" -", f["source"], "→", f["license"])
'''

TRAIN = '''
# Treino retomável: um checkpoint a cada época em RUN/checkpoints. Se a sessão cair, abra o notebook de novo,
# "Executar tudo": ele acha a execução inconclusa no Drive e continua da última época.
res = train.train(cfg, cache, RUN, ref_pool=REF_POOL)
print(json.dumps(res, indent=1))
'''

CURVES = '''
try:
    fig, png = viz.plot_curves(RUN)
    from IPython.display import display
    display(fig)
    print("curvas salvas em", png)
except Exception as e:
    print("(gráfico indisponível:", e, ")")
'''

EXPORT = '''
# Melhor checkpoint (maior Dice médio de validação) → ONNX (opset 17) → paridade com o PyTorch → latência em CPU → model card.
model, ck = train.load_best(cfg, RUN)
try:
    fig, png = viz.overlay_val(model, cache, cfg, n=6, out=RUN / "overlay_val.png")
    from IPython.display import display
    display(fig)
except Exception as e:
    print("(overlay indisponível:", e, ")")
EX = export.export_all(cfg, model, cache, RUN, data_sources=FONTES)
print(json.dumps({k: v for k, v in EX.items() if k != "latency"}, indent=1))
print("latência CPU (1 thread):", EX["latency"])
'''

FINAL_TEST = '''
# Teste final: partição de teste congelada, UMA execução por notebook (o marcador TEST_RUN.json impede repetir).
# Deixe RUN_FINAL_TEST = False até ter escolhido o modelo definitivo; mude para True só uma vez.
if RUN_FINAL_TEST:
    TESTE = pipeline.final_test(cfg, model, cache, RUN, WORK)
    print(json.dumps(TESTE["results"], indent=1))
else:
    print("RUN_FINAL_TEST = False: teste final não executado (de propósito).")
'''

PACK = '''
card = json.loads((RUN / "export" / "model_card.json").read_text())
colab.mark_done(RUN)
print("PRONTO em %.1f min.\\n" % ((time.time() - T0) / 60))
print("Arquivos para trazer de volta ao MedLens (pasta do Drive: MeuDrive/MedLens/treinos/%s/<data>/export/):" % NOTEBOOK)
for p in sorted((RUN / "export").iterdir()):
    print("  ", p.name, f"{p.stat().st_size / 1e6:.1f} MB")
print("\\nsha256:", card["onnx"]["sha256"])
print("\\nDice de validação por estrutura (< 0,5 = NÃO CONFIÁVEL, o backend não mostra por padrão):")
for k, v in card["structure_reliability"].items():
    print(f"  {k:<22} {v['val_dice']}  n={v['n_val']}  {v['status']}")
print("Ressalva:", card["disclaimer"])
print("Licença:", card["license_notes"])
# Download direto pelo navegador (opcional, só no Colab):
# from google.colab import files; files.download(str(RUN / "export" / card["name"])); files.download(str(RUN / "export" / "model_card.json"))
'''


def build(task_choices, notebook, title, descr_md, variant_default, tempo, onnx_name, extra_cfg, extra_md=""):
    badge = f"[![Abrir no Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/MineiroUaiSo/BookGenApp/blob/{BRANCH}/notebooks/{notebook}.ipynb)"
    intro = f"""
# {title}

{badge}

{descr_md}

## Como usar (3 passos)
1. **Ambiente de execução → Alterar tipo de ambiente de execução → T4 GPU** (grátis). Sem GPU o treino completo não é viável.
2. **Ambiente de execução → Executar tudo.** O Colab pede permissão para montar o Google Drive: aceite (é onde ficam os resultados).
3. Espere. Tempo esperado na T4 grátis: **{tempo}**. Teste rápido (`SMOKE = True`, dados sintéticos): ~3 minutos, só para checar que tudo funciona.

Se a sessão cair (limite de ~12 h ou ociosidade): abra o notebook de novo e **Executar tudo** — ele retoma da última época salva.

## Onde ficam os resultados
`MeuDrive/MedLens/treinos/{notebook}/<data-da-execução>/`: `checkpoints/` (a cada época), `metrics.csv`, `curvas.png`,
`overlay_val.png` e **`export/{onnx_name}` + `export/model_card.json`** (fontes de dados, licenças, divisão treino/val/teste,
métricas, sha256, ressalva "adulto, não validado em crianças").

## Avisos importantes
- **Não suba dados de pacientes.** Este notebook só baixa datasets públicos, dentro do Colab, dos hosts oficiais. Nunca envie DICOM, estudos do MedLens, imagens da Pediatria nem o IU X-Ray (CC BY-NC-ND).
- Modelo **treinado em adultos; NÃO validado em crianças.** O uso pediátrico continua bloqueado.
- Ferramenta de apoio/ensino; **não é dispositivo médico.**
- Licenças dos dados: imprimidas na célula de dados e gravadas no model card. Pesos treinados com dados CC BY-NC (PAX-Ray++, máscaras do Shenzhen) são **só para uso não comercial**.
{extra_md}
"""
    cfg_cell = f'''
# ===================== CONFIGURAÇÃO — a única célula que você precisa editar =====================
SMOKE = False            # True = teste rápido (dados sintéticos, 2 épocas, CPU, ~3 min). False = treino de verdade.
VARIANT = "{variant_default}"   # {task_choices}
EPOCHS = 60              # 60–100 recomendado; no teste rápido é ignorado
IMG_SIZE = 512           # lado da imagem de entrada (512 = padrão do projeto)
BATCH_SIZE = 16          # T4 (16 GB) aguenta 16 @512; reduza para 8 se faltar memória
PRESET = "basico"        # "basico" = alvos originais | "estendido" = + aorta (arco/asc./desc.), carina (região), artéria pulmonar, costelas D/E, escápulas, esôfago, cardiomediastino... (ver README)
PRESET = "basico"        # "basico" = alvos originais | "estendido" = + arco/ascendente/descendente da aorta, região da carina, artéria pulmonar, costelas, escápulas, esôfago, cardiomediastino (ver README)
ARCH = "unet-mnv3"       # "unet-mnv3" (MobileNetV3-Large) | "unet-effnet-lite" (EfficientNet-Lite0)
LR = 1e-3
SEED = 0
{extra_cfg}
RUN_DATE = ""            # vazio = retoma a execução inconclusa mais recente (ou cria a de hoje). Ex.: "2026-12-20" para forçar
RUN_FINAL_TEST = False   # True só no fim e UMA vez: avalia na partição de TESTE congelada
NOTEBOOK = "{notebook}"
REPO_URL = "{REPO}"
BRANCH = "{BRANCH}"
import os                # (não mexa) permite forçar o teste rápido sem editar: variável MEDLENS_SMOKE=1
SMOKE = SMOKE or os.environ.get("MEDLENS_SMOKE") == "1"
'''
    cells = [
        md(intro), code(cfg_cell, "config"),
        md("## 1. Preparação\nClona o código (só texto) e instala as dependências fixadas."), code(COMMON_SETUP),
        md("## 2. Ambiente, Drive e pasta desta execução\nNo Colab monta o Google Drive; fora do Colab usa uma pasta local."), code(COMMON_ENV),
        md("## 3. Dados públicos e divisão congelada\nUsa `backend/bench/splits.json` (hash do paciente). Treino e validação saem só do *dev*; o teste fica reservado. Há uma checagem automática de vazamento."), code(DATA),
        md("## 4. Treino\nPerda Dice + BCE mascarada por canal, AdamW + cosseno, precisão mista na GPU. Mostra o **Dice de validação por estrutura a cada época**."), code(TRAIN),
        md("## 5. Curvas"), code(CURVES),
        md("## 6. Exportar ONNX e conferir\nMelhor época → ONNX → `onnx.checker` → comparação com o PyTorch (paridade: máx |Δprob| ≤ 1e-3, Dice entre máscaras ≥ 0,999) → latência em CPU → model card. Se a paridade falhar, o notebook para: **não use** esse arquivo."), code(EXPORT),
        md("## 7. Teste final (opcional, uma vez)"), code(FINAL_TEST),
        md(f"""## 8. Resultado e como trazer de volta
Copie `{onnx_name}` e `model_card.json` (ficam em `export/`) para a máquina do MedLens, num lugar **fora do git** (por exemplo `weights/`), e aponte o backend:

```bash
export MEDLENS_RX_SEG_BACKEND=onnx          # liga (padrão é pspnet = desligado)
export {'MEDLENS_RX_ONNX_FRONTAL' if 'frontal' in notebook else 'MEDLENS_RX_ONNX_PERFIL'}=/caminho/{onnx_name}
```
O backend confere o sha256 do `.onnx` com o `model_card.json` (mesma pasta) e, em qualquer falha, volta ao caminho atual. Detalhes em `notebooks/README.md`."""),
        code(PACK),
    ]
    return nb(cells)


F_DESC = """Treina o **segmentador do tórax frontal** (pulmões D/E, coração, clavículas; na variante `frontal-nc` também traqueia, aorta, coluna e diafragma)
e exporta em **ONNX** para rodar em CPU (sem torch) no MedLens — destrava o índice cardiotorácico fora da máquina com PyTorch.
Arquitetura leve: U-Net com encoder MobileNetV3-Large (ImageNet), entrada 512×512, saída *sigmoid* por estrutura."""
P_DESC = """Treina o **segmentador do tórax em perfil (lateral)**: coração, coluna, esterno, traqueia, aorta, campo pulmonar e diafragma — as estruturas que hoje
saem só como "estimativa" por heurística. Exporta em **ONNX** (CPU, sem torch). Treino em PAX-Ray++ (radiografias **sintéticas** projetadas de TC), com aumentos
fotométricos agressivos para a ponte sintético→real. **Valide visualmente em perfis reais locais antes de ligar** (ver README)."""

nbs = {
    "MedLens_RX_01_segmentacao_frontal": build(
        '"frontal-nc" (+PAX-Ray++, 9 estruturas, só pesquisa/não comercial) | "frontal-open" (só JSRT/Montgomery/Shenzhen, 5 estruturas)',
        "MedLens_RX_01_segmentacao_frontal", "MedLens RX 01 — Segmentação do tórax frontal (treino → ONNX)", F_DESC, "frontal-nc",
        "frontal-nc ≈ 1,5–2,5 h; frontal-open ≈ 1 h (mais o download: ~20–40 min)", "medlens_rx_frontal.onnx",
        '''USE_JSRT = True          # JSRT/SCR (Zenodo 7056076, CC BY 4.0)
USE_MONTGOMERY = True    # Montgomery (NLM) + máscaras coração/clavícula (Zenodo 8108809)
USE_SHENZHEN = True      # Shenzhen (NLM) + máscaras de pulmão (Zenodo 14059288; CC BY-NC-SA → não comercial)
USE_PAXRAY = True        # PAX-Ray++ (Zenodo 23627483; CC BY-NC 4.0; só na variante frontal-nc)
PAXRAY_MAX_VOLUMES = 2500  # volumes do PAX-Ray++ usados (máx. ≈ 6.100); menos = mais rápido''',
        "\n- A variante `frontal-open` **não é garantidamente livre para uso comercial**: as máscaras do Shenzhen são CC BY-NC-SA e as imagens do JSRT/NLM são \"livres para pesquisa\". Para uma variante sem restrição NC, desligue `USE_SHENZHEN` e confirme os termos antes."),
    "MedLens_RX_02_segmentacao_perfil": build(
        '"perfil" (único)', "MedLens_RX_02_segmentacao_perfil", "MedLens RX 02 — Segmentação do tórax em perfil (treino → ONNX)", P_DESC, "perfil",
        "≈ 1,5–2,5 h (mais o download do PAX-Ray++, ~3,2 GB: ~10–20 min)", "medlens_rx_perfil.onnx",
        '''USE_JSRT = USE_MONTGOMERY = USE_SHENZHEN = False   # não há perfis reais com máscara e licença de treino
USE_PAXRAY = True        # PAX-Ray++ (Zenodo 23627483; CC BY-NC 4.0; sintético)
PAXRAY_MAX_VOLUMES = 2500  # volumes usados (máx. ≈ 6.100)''',
        "\n- O PAX-Ray++ é **sintético** (projeção de TC) e CC BY-NC: o modelo resultante é **só para uso não comercial** e pode falhar em perfis reais — confira em perfis reais locais (IU, só na sua máquina) antes de ligar."),
}
for name, n in nbs.items():
    (HERE / f"{name}.ipynb").write_text(json.dumps(n, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("escrito", name)
