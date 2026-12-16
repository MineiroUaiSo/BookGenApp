# Notebooks de treino do MedLens (RX → ONNX)

Dois notebooks de Google Colab que treinam segmentadores **leves** (U-Net com encoder MobileNetV3-Large) e exportam em **ONNX**, para o MedLens rodar em CPU sem PyTorch. Uso pessoal e de ensino; **não é dispositivo médico**.

| notebook | o que treina | saída |
|---|---|---|
| `MedLens_RX_01_segmentacao_frontal.ipynb` | tórax PA/AP: pulmões D/E, coração, clavículas (+ traqueia, aorta, coluna, diafragma na variante `frontal-nc`) | `medlens_rx_frontal.onnx` |
| `MedLens_RX_02_segmentacao_perfil.ipynb` | tórax em perfil: coração, coluna, esterno, traqueia, aorta, campo pulmonar, diafragma | `medlens_rx_perfil.onnx` |

O código de treino mora em `backend/train_rx/` (testado localmente em modo fumaça, `backend/tests/test_train_smoke.py`); os notebooks só o chamam. `notebooks/_gerar_notebooks.py` regenera os `.ipynb` (versionados **sem saídas**).

## Como abrir
- **Pelo GitHub:** botão "Open in Colab" no topo de cada notebook, ou
  `https://colab.research.google.com/github/MineiroUaiSo/BookGenApp/blob/claude/ecg-rx-ai-reader-nd20rs/notebooks/<arquivo>.ipynb`
- **Pelo Google Drive:** copie os `.ipynb` para `MeuDrive/MedLens/colab/`, clique com o botão direito → *Abrir com → Google Colaboratory*.

## Passo a passo
1. **GPU:** *Ambiente de execução → Alterar tipo de ambiente de execução → T4 GPU* (grátis). Sem GPU o treino completo não é viável.
2. Edite **só a primeira célula de código** (config): `SMOKE`, `VARIANT`, `PRESET`, `EPOCHS`, `IMG_SIZE`…
3. **Ambiente de execução → Executar tudo.** Aceite a montagem do Google Drive.
4. **Teste rápido primeiro:** `SMOKE = True` (dados sintéticos, 2 épocas, ~3 min) confirma que o ambiente funciona. O modelo resultante não tem valor.
5. Tempo esperado (T4 grátis, `SMOKE = False`): frontal ≈ 1–2,5 h; perfil ≈ 1,5–2,5 h; mais 20–40 min de download na 1ª vez. A sessão grátis cai em ~12 h ou por ociosidade: abra de novo e **Executar tudo** — retoma da última época (um checkpoint por época).

## Presets de estruturas (`PRESET`)
- **`basico`** (padrão): frontal-open 5 (pulmões D/E, coração, clavículas D/E); frontal-nc 9 (+ traqueia, aorta, coluna, diafragma); perfil 7 (coração, coluna, esterno, traqueia, aorta, campo pulmonar, diafragma).
- **`estendido`** (frontal-nc e perfil): tudo acima + as classes do PAX-Ray++/CXAS (mesmas 159) que o app sabe mostrar, fundindo classes finas:

| estrutura nossa | classe(s) PAX-Ray++/CXAS (união) | vistas |
|---|---|---|
| `aorta` | `aorta` (total) | F, P |
| `aorta_arch` (botão aórtico) / `aorta_ascending` / `aorta_descending` | `aortic arch` / `ascending aorta` / `descending aorta` | F, P |
| `trachea` / `tracheal_bifurcation` (região da carina) | `trachea` / `tracheal bifurcation` | F, P |
| `pulmonary_artery` | `pulmonary artery` | F, P |
| `cardiomediastinum`, `esophagus` | idem | F, P |
| `ribs_left` / `ribs_right` | todas as `anterior|posterior Nth rib left|right` (união por lado) | F |
| `ribs` | todas as `… Nth rib` sem lado + `12th rib` (união) | P |
| `left_scapula` / `right_scapula` | `scapula left` / `scapula right` | F |
| `left_diaphragm` / `right_diaphragm` | `left hemidiaphragm` / `right hemidiaphragm` | F |
| `sternum` | `sternum` | F (e já no básico do perfil) |
| `thoracic_spine` | `thoracic spine` | P |

**Não existe nas 159 classes (não dá para treinar aqui):** brônquios principais, hilo pulmonar, vasos pulmonares periféricos (só a artéria pulmonar central), úmero. A **carina como ponto** e o hilo vêm só dos *landmarks* do CXAS (`LandmarkDetector`), fora desta segmentação; a região `tracheal_bifurcation` é o substituto. O mapeamento é por regex sobre `labels.csv` do PAX-Ray++ (`train_rx/config.py::PAX_NAMES`), conferido em tempo de execução (erro explícito se uma classe não existir na vista).

**Confiabilidade por estrutura:** o model card traz o Dice de validação de cada estrutura. Dice < 0,5 → `"nao_confiavel"` e a estrutura entra em `default_hidden`: o backend (`app/rx/seg_onnx.py`) **não a mostra por padrão** (`MEDLENS_RX_ONNX_SHOW_UNRELIABLE=1` mostra para depuração). Dice de validação vem do *dev* (e, no PAX-Ray++, de rótulos sintéticos de TC): não é desempenho clínico.

## Onde ficam os resultados
`MeuDrive/MedLens/treinos/<notebook>/<data>/` — `checkpoints/` (`ckpt_last.pt`, `ckpt_best.pt`), `metrics.csv` (perda e Dice por estrutura por época), `curvas.png`, `overlay_val.png`, `config.json`, `test_report.json` (se rodar o teste final) e **`export/`** com `medlens_rx_frontal.onnx` ou `medlens_rx_perfil.onnx`, `model_card.json` (e cópia `<nome>.model_card.json`) e `.sha256`.
Dados baixados e caches ficam no disco temporário do Colab (`/content/medlens_work`), não no Drive.

## Como trazer o `.onnx` de volta ao MedLens
Baixe da pasta `export/` do Drive (ou `files.download` na última célula) e guarde **fora do git** (ex.: `weights/`), com o `model_card.json` ao lado. Na máquina do backend:
```bash
pip install onnxruntime                       # extra: pip install -e "backend[rx-onnx]"
export MEDLENS_RX_SEG_BACKEND=onnx            # padrão = pspnet (ONNX desligado); 'auto' = ONNX se houver pesos válidos
export MEDLENS_RX_ONNX_FRONTAL=/caminho/medlens_rx_frontal.onnx
export MEDLENS_RX_ONNX_PERFIL=/caminho/medlens_rx_perfil.onnx      # alias aceito: MEDLENS_RX_ONNX_LATERAL
```
O backend confere o sha256 contra o model card e, em qualquer erro, volta ao caminho atual. **O gancho em `analyze.py` ainda depende do patch** `docs/planning/patches/G_seg_onnx_hook.patch` (aplicado pelo orquestrador). **Modo pediátrico nunca usa ONNX.** Antes de ligar o perfil: julgue visualmente em perfis reais locais (o treino é sintético).

## Dados, licenças e privacidade
- **Nenhum dado de paciente sobe ao Colab.** Só datasets públicos baixados lá dentro dos hosts oficiais (zenodo.org; openi.nlm.nih.gov), sem segredos/tokens. Nunca envie DICOM, `data/studies`, imagens da Pediatria nem o IU X-Ray (CC BY-NC-ND; não é usado no treino).
- **JSRT/SCR** (Zenodo 7056076): máscaras CC BY 4.0; imagens JSRT "livres para pesquisa". **Montgomery** (NLM; máscaras de coração/clavícula CC BY 4.0, Zenodo 8108809): termos NLM de pesquisa. **Shenzhen** (NLM; máscaras Stirenko, Zenodo 14059288): **CC BY-NC-SA — não comercial**. **PAX-Ray++** (Zenodo 23627483): **CC BY-NC 4.0**, imagens **sintéticas** (projeção de TC) com pseudo-rótulos. Logo, a variante `frontal-open` **também não é garantidamente livre de restrição NC** (Shenzhen, JSRT). Os pesos herdam a restrição: uso pessoal/ensino/pesquisa. Os textos exatos são impressos na célula de dados e gravados no model card.
- **Divisões:** `backend/bench/splits.json` (hash do paciente; JSRT/Montgomery/Shenzhen 70% dev). Treino/validação só do *dev* (validação = hash `val|paciente` < 15%); o teste congelado só entra na célula "teste final" (1 vez; marcador `TEST_RUN.json`); PAX-Ray++: partição oficial `train_val` do `metadata.csv` (a `test` é a do teste local) — **registrar `paxray_trainval` em `splits.json`** com `docs/planning/patches/G_splits_paxray_trainval.patch`. Há asserts de vazamento (id de teste e paciente compartilhado).
- Menores de 18 anos do Montgomery/Shenzhen são **excluídos** do treino (modelo adulto). O PAX-Ray++ vem de TCs de adultos (origem declarada nas fontes, sem idade por exame: não verificado). **Modelo não validado em crianças; uso pediátrico segue bloqueado.**

## Rodar localmente (CPU, fumaça)
```bash
cd backend && python -m train_rx.train --smoke --task frontal-nc --out /tmp/smoke   # ou --task perfil --preset estendido
python -m pytest tests/test_train_smoke.py tests/test_rx_seg_onnx.py
MEDLENS_SMOKE=1 jupyter nbconvert --to notebook --execute notebooks/MedLens_RX_01_segmentacao_frontal.ipynb --output-dir /tmp/nb
```
Fora do Colab o Drive não é montado (pasta local `MEDLENS_RUNS`, padrão `~/MedLens_runs`).


## Repositório privado?
Se o GitHub do projeto for privado, a célula de preparação não consegue clonar. Nesse caso:
1. Crie um token no GitHub (Settings → Developer settings → Fine-grained token, **somente leitura** do repositório `BookGenApp`).
2. No Colab, clique no ícone de chave (**Secrets**), adicione `GITHUB_TOKEN` com o valor do token e ative "Acesso do notebook".
3. Rode de novo. O token nunca é impresso nem salvo no Drive.
