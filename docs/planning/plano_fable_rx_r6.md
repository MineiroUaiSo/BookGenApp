# Plano Fable — RX rodada 6 (treino em GPU → ONNX, filtros, alertas, perfil/3D, regiões, bench)

Papéis: **Fable planeja · Opus orquestra · Sonnet executa.** Só plano: nada aqui foi implementado nem medido nesta
sessão; os números de "estado" vêm dos documentos citados. ECG fora de escopo (não tocar `backend/app/ecg`,
`docs/benchmarks/ecg*`, trilhas ECG). Ferramenta de apoio/ensino, não dispositivo médico: todo texto novo mantém o aviso,
passa pelo léxico (`app/rx/lexico.py`) e pela barreira (`claim_check.py`); nunca "normal", nunca "afastado".

Ler antes de qualquer lote: `RETOMADA.md`, `docs/planning/plano_fable_r2.md`, `docs/RX-LAUDO-CONFIAVEL-SPEC.md`,
`docs/RX-PERFIL-3D-NOTA.md`, `docs/RX-HEART-MASK-NOTA.md`, `docs/benchmarks/{rx.md,trilha_r2_calib_log.md,
trilha_r2_cxas_log.md,abdome_spec.md}`, `backend/bench/splits.json`, `backend/bench/tuning/README.md`, skill
`rx-systematic-reading`. Convenção da casa: um worktree/branch `wt/r6-<lote>` por lote, log em
`docs/benchmarks/trilha_r6_<lote>_log.md`, merge em sequência pelo orquestrador, suíte completa a cada merge.
Licenças e tamanhos de datasets abaixo marcados **(conferir)** são de memória: o executor confirma na página oficial
e grava o texto exato no log antes de baixar.

## 0. De onde partimos (o que já existe — não refazer)

| Tema | Já feito (fonte) | Lacuna que este plano ataca |
|---|---|---|
| Segmentação frontal | PSPNet ChestX-Det via torchxrayvision (pulmões 0,86, coração 0,93 JSRT; ICT MAE 0,027, viés −0,026) | Exige torch: **não cabe no `medlens-api` (Vercel)** → pendência F1 (ICT pediátrico) parada; borda esquerda do coração curta (`RX-HEART-MASK-NOTA`) |
| Alertas do DenseNet | Limiar por patologia a 90% de espec. + calibração isotônica + zona "indeterminado" (`app/rx/calibration.py`, `bench/tuning/rx_{thresholds,calibration}.json`; trilha r2-calib) | Curvas em 800 estudos (13 derrames, 20 consolidações): IC largos; sem teste externo; pneumotórax/edema/nódulo sem curva; ensemble TXRV não feito |
| Derrame por geometria | Regra do ângulo costofrênico **rebaixada** (`costophrenic_demoted`) | Nenhuma regra geométrica nova |
| ICT | Só com coração de modelo (R1); limitações declaradas (H1); AP → "borderline" | Corte único 0,50; faixa cinzenta 0,47–0,53 = decisão do dono pendente; heurística AP por escápulas não validada |
| "Normal" | Laudo determinístico nunca diz "normal"; gate fora de escopo (`scope.py`, 4,4%) | Taxa de "sem alertas" em `rx.normal` não rerodada desde a calibração |
| Perfil | `seg_lateral.py` (pulmão/diafragma ligados — M1); coração/coluna/esterno/traqueia = priors "estimativa"; CXAS mede 0,94 mas fica atrás de `MEDLENS_RX_CXAS=1` (licença de pesquisa) | Coração/coluna reais não saem por heurística; 10% dos perfis sintéticos viram `OTHER` |
| 3D | D3: perfil parcial, 422 acionável, modo imagem real; 36/40 pares sintéticos; 5 pares reais só visual | Taxa em pares reais com N útil nunca medida; bench pareia por metadado ruidoso |
| Regiões | Gate fora de escopo; conflito tag × imagem; `rx_region_bench` (10 DICOM); abdome só gás | Região sem tag fora do tórax não medida com N; Pediatria pede "detecção de região" |
| Filtros de imagem | **Nada** (`render.png` só `wc/ww`) | Lote A |

## 1. Disciplina de dados (congelada — respeitar `bench/splits.json` e `tests/test_no_test_leak.py`)

- **IU X-ray = só dev** (vazamento TXRV). Não existe "teste IU". Estimativa honesta dentro do IU = **validação cruzada
  por estudo** (5 folds, semente 0, como `bench/calibrate_rx.py`), reportada como "IU dev, CV" com ressalva de otimismo.
- **PAX-Ray++ local (`rx_masks_other`) = só teste** (partição oficial de teste). Proibido treinar/ajustar nele. Os priors
  laterais atuais foram ajustados numa amostra dele antes do congelamento (`rx_fix_log.md`): registrar como "queimado
  para priors laterais".
- JSRT / Montgomery / Shenzhen: `patient_hash` (md5 do id do paciente % 100 < 70 → dev). Treino e validação saem do
  **dev**; teste 1 vez no fim do lote. Os notebooks importam `backend/bench/splits.py` do repositório clonado — **não
  reimplementar o hash**.
- **Fontes novas entram em `splits.json` antes do uso** (commit próprio do orquestrador): `paxray_train` e `paxray_val`
  (partições oficiais do Zenodo; `dev_only`), `europepmc_rx` (`patient_hash` sobre `^(PMC\d+)`, 70% dev; rótulo fraco),
  qualquer outro conjunto de treino (`dev_only`). `wikimedia_rx`/`medpix`, se usados: `external_test`.
- Teste externo de alertas depende de credencial (VinDr-CXR/BRAX/VinBigData) — decisão do dono; sem ela, metas de alerta
  são "dev (CV) + externo fraco (legendas)".
- Todo número com N e IC95% (Wilson / bootstrap por paciente). Amostra enriquecida → VPP só reponderado à prevalência.
- **Nenhum PHI sai da máquina**: Colab/Kaggle só recebem datasets públicos baixados lá dentro; nunca DICOM do usuário,
  nunca `data/studies`, nunca os 10 DICOM de exemplo, nunca imagens da Pediatria. IU (CC BY-NC-ND) não é usado no treino.

## 2. Lotes (arquivos exclusivos; paralelizáveis)

| Lote | Arquivos exclusivos | Depende de |
|---|---|---|
| **G** treino GPU → ONNX (**primeiro**) | `notebooks/`*, `backend/bench/cxas_bench.py` (G0), `backend/train_rx/`* (pacote de treino importado pelos notebooks), `backend/app/rx/seg_onnx.py`*, `backend/bench/onnx_parity.py`*, `backend/tests/test_rx_seg_onnx.py`*, `backend/tests/test_train_rx_smoke.py`*, extra `rx-onnx` em `backend/pyproject.toml`, `docs/RX-ONNX-MODELOS.md`* | registro de `paxray_train/val` em `splits.json` |
| **A** filtros | `backend/app/rx/filters.py`*, `backend/app/api/studies.py`, `backend/tests/test_rx_filters.py`*, `frontend/src/features/rx/{RXViewer,ViewerPane}.tsx`, `frontend/src/features/rx/filters.ts`*, `frontend/src/api/client.ts`, `frontend/src/types/api.ts`, `frontend/src/test/{filters.test.tsx*,client.test.ts}`, seção de endpoint em `docs/CONTRACTS.md`, linha no `README.md` | nada |
| **B0** cache IU completo | `backend/bench/rx_round2.py` (reescrever), `data/bench/` | nada |
| **B** alertas e regras | `backend/app/rx/{findings,measure,calibration}.py`, `backend/bench/{calibrate_rx,tune_rx_thresholds}.py`, `backend/bench/rx_rules_eval.py`*, `backend/bench/tuning/rx_*.json`, `knowledge/rx_signs.yaml`, `backend/tests/test_rx_{calibration,findings_r6*}.py`; `app/rx/{ficha,laudo}.py` só se um código de achado mudar | B0 |
| **C** 3D + integração do perfil | ramo lateral de `seg_heuristic.py`, `backend/app/rx/seg_lateral.py`, `backend/app/rx/cxas_runner.py`, `backend/app/recon3d/`, `backend/bench/recon3d_drr.py`*, `backend/bench/{rx_profile_pairs,rx_profile_real}.py`, `backend/bench/rx_recon_iu.py`*, `backend/tests/test_{rx_lateral*,recon3d}.py` | C1 nada; C2 depende de G-B |
| **D** regiões não-tórax | `backend/app/rx/region.py`*, ramo `nochest` de `view.py`, `segment_abdomen`/`segment_bones`/`classify_region_heuristic` em `seg_heuristic.py`, `app/rx/scope.py`, `backend/bench/{rx_region_bench,abdomen_bench}.py`, `backend/tests/test_rx_region_r6.py`* | `europepmc_rx` em `splits.json` |
| **E** bench + docs | `backend/bench/rx_bench.py`, `docs/benchmarks/rx.md`, `docs/benchmarks/trilha_r6_*_log.md`, `RETOMADA.md` | tudo mesclado |

\* novo. `backend/app/rx/analyze.py`, `backend/app/rx/seg_model.py`, `backend/app/schemas.py`,
`backend/app/api/analysis.py`, `api/` do `medlens-api` e `bench/splits.json` são pontos compartilhados: **só o
orquestrador** aplica os ganchos (cada lote entrega o patch descrito em "gancho"). Mesclar C antes de D (mesmo arquivo,
funções diferentes). Ordem: G (código + notebooks) , A e B0 já, em paralelo; B, C1, D em paralelo; o treino em si roda
no Colab quando o usuário abrir os notebooks; C2 e a ligação ONNX depois dos pesos; E por último.
Aceite comum: `cd backend && python -m pytest -q` e `cd frontend && npm test -- --run && npm run build` verdes; nada de
`data/`, `weights/`, `*.onnx`, `*.pt` no git; sem push em `main`, sem deploy.

---

### Lote G — Treino em Colab/Kaggle (T4 grátis) → ONNX para inferência em CPU  **[primeiro; aprovado pelo usuário]**

Objetivo: dois modelos pequenos de segmentação exportados em ONNX, rodando com `onnxruntime` (sem torch):
**G-A frontal** (destrava F1: ICT no `medlens-api`/Vercel) e **G-B perfil** (destrava coração/coluna/traqueia/aorta reais
para descrição e 3D). O agente Sonnet **escreve e testa em modo fumaça (CPU)**; quem roda o treino de verdade é o
usuário no Colab (ou o orquestrador, se tiver GPU) — o plano não pressupõe GPU nesta máquina.

**Ressalva obrigatória (vai no model card, no log e na UI):** modelos treinados em **adultos**. **Não validados em
crianças.** O uso pediátrico (ICT no `medlens-api`) **continua bloqueado** até avaliação em conjunto pediátrico com
máscaras (ver G8); ICT pediátrico não usa o corte de adulto (lactente até ≈ 0,60; timo) — tabela P-CLIN-1 pendente.

**G0. Antes de treinar: medir o CXAS como professor (1 dia de Sonnet, CPU, sem treino).** O CXAS já está integrado
(`MEDLENS_RX_CXAS=1`, `seg_cxas.py` + `cxas_runner.py`, venv próprio) e já foi medido no PAX-Ray++ teste (100+100
imagens, `trilha_r2_cxas_log.md`): PA coração 0,950 / aorta 0,897; **perfil coração 0,942, coluna 0,933** — acima de
qualquer meta de treino do zero. Falta o que decide: (a) **20 perfis + 20 frontais IU reais** (locais), overlays
julgados visualmente antes de qualquer número, lado a lado com o caminho atual, + sanidade anatômica automática;
(b) latência em CPU (`cxas_bench --stage latency`) e memória; (c) lista exata de classes úteis no perfil (coração,
vértebras, esterno, traqueia, aorta, pulmões, hemidiafragmas). Não rerodar o PAX-Ray teste só para repetir o número
(já gasto 1 vez; citar o log). **Decisão por G0:**
- CXAS plausível nos reais (≥ 16/20 coração e coluna; ≥ 12/20 traqueia/aorta) → **G-B vira destilação professor→aluno**:
  CXAS pseudo-rotula perfis e o aluno pequeno aprende a reproduzi-lo; **G-A idem** (CXAS e/ou PSPNet pseudo-rotulam
  frontais públicos reais, além dos rótulos manuais de JSRT/Montgomery/Shenzhen). O treino do zero em PAX-Ray++ fica
  como complemento (rótulo de TC) e plano B.
- CXAS implausível nos reais → treino direto em PAX-Ray++ train com os aumentos de G4, e o portão de G8 decide.
Pseudo-rotulagem roda **dentro do Colab** (o CXAS usa GPU lá) sobre imagens públicas baixadas lá; nunca sobre IU local
nem dados de paciente. Licença do aluno destilado: o card do CXAS diz MIT **e** "research use only", e os encoders
(DINOv3/RAD-DINO) têm termos próprios não verificados → o aluno herda a dúvida; fechar o parecer (T0 pendente do
r2-cxas) e levar ao dono (§3.1) antes de pôr qualquer aluno no `medlens-api`.

**G1. Dados, licenças, splits**

| Conjunto | Uso | Estruturas | Licença | Split |
|---|---|---|---|---|
| JSRT + SCR (247) | G-A treino/val/teste | pulmões D/E, coração, clavículas | JSRT: uso de pesquisa com termo; SCR: pesquisa **(conferir)** | `patient_hash` de `splits.json` |
| Montgomery (138) | G-A treino/val/teste | pulmões D/E | NLM, domínio público **(conferir)** | `patient_hash` |
| Shenzhen (566 com máscara) | G-A treino/val/teste | pulmões (união; separar D/E por componente + linha média) | NLM, pesquisa **(conferir)** | `patient_hash` |
| PAX-Ray++ train/val, frontal (Zenodo 23627483) | G-A treino/val | pulmões, coração, clavículas, traqueia, aorta, coluna, diafragma… (pseudo-rótulo de TC, **sintético**) | CC BY-NC 4.0 | oficial; registrar `paxray_train`/`paxray_val` |
| PAX-Ray++ train/val, perfil | G-B treino/val | coração, coluna, esterno, traqueia, aorta, cardiomediastino; pulmões/diafragma se o JSON oficial tiver (o manifest local só lista 6 — **conferir no `paxray_train.json`**) | CC BY-NC 4.0 | oficial |
| PAX-Ray++ test (local, 400+400) | **só teste final**, 1 execução | idem | CC BY-NC | `external_test` (já congelado) |
| Pseudo-rótulo de professor (CXAS se G0 aprovar; PSPNet sempre) em NIH ChestX-ray14 (amostra de 5–10 mil frontais; perfis reais públicos: PadChest/CheXpert têm perfil mas exigem cadastro — **conferir**; sem perfis reais abertos, destilar nos perfis PAX-Ray++ train com aumentos) | destilação de G-A e G-B (reais, variedade AP/portátil) | as do professor, mapeadas para os canais do aluno | NIH: uso livre com citação **(conferir)**; pesos TXRV **(conferir)** | `dev_only`; nunca métrica |
| Opcional: CheXmask (PhysioNet) | G-A treino extra (pulmões+coração em imagens reais) | pulmões, coração | CC BY 4.0 para máscaras **(conferir)**; imagens de origem têm termos próprios — usar só as de acesso aberto | `dev_only` |
| IU (20 perfis + 20 frontais) | **só sanidade visual local** depois do treino | – | CC BY-NC-ND | dev; nunca sobe ao Colab |

Consequência de licença: pesos treinados com PAX-Ray++ herdam a restrição **não comercial**. Entregar **duas variantes
de G-A**: `frontal-open` (só JSRT/Montgomery/Shenzhen + destilação NIH; candidata ao `medlens-api`) e `frontal-nc`
(+ PAX-Ray++; mais estruturas, uso local/pesquisa). G-B só existe como NC. Decisão do dono (§3): qual variante vai
para onde, e onde hospedar os pesos (fora do git: `weights/` local + repositório **privado** no Hugging Face ou Drive).

**G2. Arquitetura e orçamento**
- U-Net com encoder MobileNetV3-Large ou EfficientNet-Lite0 (pré-treinado ImageNet; `segmentation_models_pytorch` ou
  implementação própria em `backend/train_rx/models.py` para não depender de lib em produção), ou LR-ASPP MobileNetV3.
  Entrada 1 canal 512×512 (replicar para 3 no primeiro conv ou adaptar pesos por média), saída N canais **sigmoid**
  (estruturas se sobrepõem: coração × pulmão retrocardíaco, coluna × mediastino).
- Limites: ONNX ≤ 25 MB (FP32; FP16/quantização dinâmica só se a paridade segurar), CPU 1 thread < 1 s @512 (medir
  nesta máquina e anotar), opset 17, eixos fixos, só operadores padrão (sem `grid_sample`/custom).
- Canais G-A: `right_lung, left_lung, heart, right_clavicle, left_clavicle` (+ `trachea, aorta, spine, diaphragm` na
  variante NC). Conjuntos com rótulo parcial → **perda mascarada por canal** (Montgomery/Shenzhen só contribuem nos
  pulmões). Canais G-B: `heart, spine, sternum, trachea, aorta, lung_field, diaphragm` (os dois últimos só se houver
  rótulo; senão continuam vindo de `seg_lateral`).
- Perda Dice + BCE; AdamW, cosine, AMP; 60–100 épocas; lote 16 @512 na T4. Estimativa: G-A ≈ 1–2 h, G-B ≈ 1–2 h; pseudo-rotulagem com CXAS na T4 ≈ 1–2 h para 10 mil imagens (medir em 100 antes).
- Destilação: perda nos rótulos duros do professor (limiar 0,5) + rótulos manuais/TC onde existem, com peso maior para estes; descartar pseudo-rótulos que falhem na sanidade anatômica; canal sem rótulo confiável fica mascarado na perda.

**G3. Pré-processamento idêntico treino × inferência (fonte única em `backend/train_rx/preprocess.py`, numpy puro,
importado também por `app/rx/seg_onnx.py`):** cinza → autocrop de bordas planas (`_common.autocrop`) → redimensionar
para 512×512 **sem preservar proporção** (como o PSPNet hoje; registrar a escolha) → normalização por percentis 0,5–99,5
para [0,1]. Convenção de lado igual à do app: esquerda da imagem = direita do paciente; **flip horizontal como aumento
troca os canais D/E** no frontal (ou não usar flip no frontal); no perfil o flip é livre (coluna de qualquer lado).

**G4. Aumentos (albumentations ou numpy próprio; todos com probabilidade e semente registradas)**
- Geométricos: escala 0,75–1,25, translação ±10%, rotação ±15° (+ rot90 raro p=0,02 para robustez), perspectiva leve
  (foto de tela/negatoscópio), crop/zoom parcial, padding/letterbox preto e branco (bordas).
- Fotométricos: gama 0,5–2,0, contraste/brilho, CLAHE aleatório, **inversão de polaridade (p=0,1; MONOCHROME1)**,
  equalização, janela aleatória (simula wc/ww), vinheta.
- Degradação: redução para 128–256 px e reampliação (baixa resolução/miniatura), JPEG q 20–60, borrão gaussiano e de
  movimento, ruído gaussiano/Poisson, **moiré e meio-tom (impressão)**, reflexo/gradiente de iluminação e faixa de
  brilho (foto de filme), bandas.
- Oclusões: texto e marcadores "D/E/L/R" sintéticos, setas, retângulos (tarja de anonimização), fios/eletrodos como
  linhas finas claras, colimação.
- Ponte sintético→real (essencial no G-B e no PAX-Ray frontal): misturar estilos com *histogram matching* contra
  radiografias reais do **dev** (JSRT/Montgomery dev no frontal; para o perfil, não há reais com licença de treino →
  usar só fotometria agressiva e validar visualmente no IU local).

**G5. Estrutura dos notebooks (`notebooks/`, executáveis de cima a baixo na T4 grátis; também rodam no Kaggle)**
- `rx_seg_pseudolabel.ipynb` (professor → máscaras em cache no Drive), `rx_seg_frontal_train.ipynb`, `rx_seg_lateral_train.ipynb`, `rx_seg_export_eval.ipynb`. Notebooks **finos**: células
  chamam funções de `backend/train_rx/` (dados, modelo, treino, export) — a lógica fica em `.py` testável.
- Células: (0) aviso "não suba dados de pacientes; só datasets públicos" + checagem de GPU; (1) `git clone` do
  repositório na branch + `pip install` fixado (versões travadas num `notebooks/requirements-colab.txt`); (2) montar
  Drive (`/content/drive/MyDrive/medlens_rx/` — checkpoints, logs, cache de dados; no Kaggle, `/kaggle/working`);
  (3) download com checksum e cache (Zenodo PAX-Ray++ train/val; JSRT/SCR, Montgomery, Shenzhen pelos mesmos
  coletores de `backend/medlens_data/collectors/` quando possível), licenças impressas; (4) montar splits via
  `bench.splits` e **assert de que nenhum id de teste entra no treino/val**; (5) treino **retomável** (checkpoint a
  cada época com modelo+otimizador+scheduler+época+semente; `--resume` automático se existir; salvar "melhor por Dice
  de validação"); (6) curvas e Dice por canal na validação; (7) export ONNX + paridade + latência CPU; (8) empacotar
  `rx_seg_<alvo>_<variante>_v1.onnx` + `model_card.json` (data, commit, datasets, licenças, canais, pré-processamento,
  métricas de validação, sha256, ressalva adulto/pediatria) no Drive.
- **Modo fumaça** (`SMOKE=1` ou `python -m train_rx.train --smoke`): dados sintéticos (fantomas de
  `tests/test_rx_phantoms.py`) 8 imagens 128 px, 2 épocas em CPU, export e paridade — < 60 s; é o que o CI roda
  (`tests/test_train_rx_smoke.py`, `pytest.importorskip("torch")` e `("onnxruntime")`). Opcional: executar os notebooks
  em fumaça com `nbclient` se instalado.
- Sessão do Colab cai em ~12 h/ociosidade: nada depende de estado em memória; cada célula é idempotente.

**G6. Export e paridade** (`backend/bench/onnx_parity.py`): `torch.onnx.export` (opset 17) → `onnx.checker` →
`onnxruntime` CPU vs torch nas mesmas 20 imagens de validação: `max|Δprob|` ≤ 1e-3 (FP32) e Dice entre máscaras
torch × ONNX ≥ 0,999; se quantizar, queda de Dice de validação ≤ 0,005 por canal. Latência: média e p95 de 20
execuções, 1 thread. Falhou → não publicar o artefato.

**G7. Integração no app** (`backend/app/rx/seg_onnx.py`; `onnxruntime` em extra opcional `rx-onnx`, import preguiçoso)
- `available(kind)`, `segment_frontal(work) -> dict[str, mask] | None`, `segment_lateral(work, posterior) -> dict | None`;
  pesos por `MEDLENS_RX_ONNX_FRONTAL` / `MEDLENS_RX_ONNX_LATERAL` (caminho) ou `weights/…`; verificação de sha256 contra
  o `model_card.json`; sessão em cache; qualquer erro → `None` (falha suave, log).
- Flags **desligadas por padrão** até o aceite: `MEDLENS_RX_SEG_BACKEND=pspnet|onnx|auto`. Gancho em `analyze.py`:
  frontal — com `onnx` ativo e plausível (`seg_model.masks_plausible`), usar; senão PSPNet; senão heurística. Perfil —
  ONNX antes de `segment_chest_lateral`; estruturas de modelo perdem a marca "estimativa", as demais mantêm.
  `quality["segmentação"]` diz qual caminho rodou; `origin="model"`. A detecção de incidência/região continua na
  PSPNet onde ela existir; **sem torch** (Vercel) a incidência vem do que o médico declara (como hoje no oneshot).
- `medlens-api`: só depois do aceite e da decisão de licença/pediatria; conferir limite de tamanho do bundle da Vercel
  com `onnxruntime` + modelo; ICT pediátrico continua desligado por flag própria.
- `/health` reporta backend de segmentação e versão/sha do modelo. Testes `test_rx_seg_onnx.py`: sem pesos → fallback;
  com ONNX minúsculo gerado no teste (fumaça) → formas, canais, ordem D/E, sha divergente recusado.

**G8. Avaliação e aceite** (pelo bench existente, modo novo `--models onnx` — patch em `rx_bench.py` entregue ao lote E;
enquanto isso `cxas_bench.py`-style script local)

| Modelo | Onde | Meta |
|---|---|---|
| G-A | **dev** JSRT (val) | coração Dice ≥ 0,90; pulmões (união) ≥ 0,92; clavículas ≥ 0,75 |
| G-A | dev Montgomery/Shenzhen (val) | pulmões ≥ 0,93 |
| G-A | **teste** JSRT/Montgomery/Shenzhen (hash), 1 execução | não inferior ao PSPNet por estrutura (bootstrap pareado; margem −0,01); ICT MAE ≤ 0,027 e \|viés\| ≤ 0,02 |
| G-A | PAX-Ray++ teste frontal (variante NC; a `open` é só descritiva) | coração ≥ 0,85, pulmões ≥ 0,85 |
| G-A | robustez (dev): mesma imagem invertida, rot ±10°, 256 px, JPEG q30, foto simulada | queda de Dice ≤ 0,05 vs limpa |
| G-A | sanidade visual: 20 frontais IU locais + 10 DICOM de exemplo (overlays vistos com Read, lado a lado com PSPNet) | ≥ 18/20 plausíveis; nenhum erro de lado |
| G-B | PAX-Ray++ **val** (dev) | coração ≥ 0,70; coluna ≥ 0,65; traqueia ≥ 0,40; aorta ≥ 0,35; esterno ≥ 0,45 |
| G-B | PAX-Ray++ **teste** local (400), 1 execução | coração ≥ 0,65 (hoje 0,50 PSPNet+priors); se destilado, coração ≥ 0,85 e ≥ professor − 0,05 por estrutura; demais reportados. Ressalva: o CXAS pode ter visto esses volumes (log r2-cxas) → número possivelmente otimista |
| G-B | **20 perfis IU reais** (locais; julgados visualmente **antes** de ver Dice, lado a lado com o caminho atual) + sanidade automática (coluna posterior ao coração, traqueia acima, esterno anterior) | ≥ 16/20 plausíveis para coração e coluna; ≥ 12/20 traqueia/aorta. **Passa no sintético e falha aqui → não ligar**; documentar |
| ambos | paridade/latência/tamanho (G6, G2) | cumpridos |
| pediatria | conjunto pediátrico com máscaras (a obter; candidatos a avaliar licença: VinDr-PCXR, pediátricos do Shenzhen/Montgomery por idade no manifest) | **sem isso, flag pediátrica permanece desligada**; registrar N pediátrico existente no dev como descritivo |

Riscos: domínio sintético→real no perfil (o maior); JSRT pequeno (viés de aparelho/época: destilação NIH mitiga);
licença NC dos pesos; drift treino×inferência no pré-processamento (mitigado por fonte única G3); Colab instável
(checkpoints); o usuário precisa rodar os notebooks — entregar `notebooks/README.md` com o passo a passo em pt-BR
(abrir no Colab, ativar T4, rodar tudo, onde ficam os arquivos, como trazer o `.onnx` + `model_card.json` de volta).

---

### Lote A — Filtros de realce (inspirado em robocorp/example-x-ray-image-processing)

Referência: `xray.py` do exemplo (Apache-2.0) usa `scipy.ndimage` — bordas tipo Canny (`fourier_gaussian` + `prewitt`),
`gaussian_gradient_magnitude`, `gaussian_laplace`, Sobel. É demo de RPA: **só inspiração**, sem dependência; citar a
origem em comentário do módulo e no README.

1. `backend/app/rx/filters.py` (numpy/scipy/scikit-image; sem torch): `FILTERS` (id, rótulo, dica, parâmetros com
   faixa/padrão) e `apply_filter(img_u8, name, strength=None, sigma=None) -> uint8` de mesma forma; `ValueError` para
   nome/parâmetro inválido. `sigma` em pixels de uma imagem de 1024 px (escalar por `max(H,W)/1024`); lado > 2048 →
   reduzir, filtrar, reampliar. Saídas de borda reescaladas pelos percentis 1–99,5.

   | id | implementação | parâmetros | dica pt-BR (tooltip) |
   |---|---|---|---|
   | `none` | identidade | – | Imagem original |
   | `clahe` | `skimage.exposure.equalize_adapthist` | strength 0,5–4 (1) | Realça regiões de baixo contraste: retrocardíaco, bases, partes moles |
   | `unsharp` | `skimage.filters.unsharp_mask` | sigma 1–8 (2), strength 0,5–3 (1,5) | Acentua contornos finos: trama vascular, linhas, borda de nódulo |
   | `edges` | `ndi.fourier_gaussian` → `ndi.prewitt` x/y → magnitude | sigma 1–6 (2) | Bordas: linha pleural (pneumotórax), contorno das costelas e do diafragma |
   | `gradient` | `ndi.gaussian_gradient_magnitude` | sigma 1–6 (2) | Transições de densidade: cortical das costelas, silhueta cardíaca |
   | `log` | `−ndi.gaussian_laplace` | sigma 1–8 (3) | Estruturas arredondadas pequenas (nódulo, granuloma) e linhas finas |
   | `sobel` | `ndi.sobel` x/y → magnitude | – | Bordas sem suavização (corticais, traços de fratura); mais ruidoso |
   | `invert` | 255 − x | – | Negativo: alguns nódulos e linhas ficam mais evidentes |
   | `bone` | janela p55–p99,7 + gama 0,8 + unsharp leve | strength 0,5–2 (1) | "Janela óssea": costelas, clavículas, coluna |
   | `soft` | janela p1–p80 + CLAHE leve | – | Partes moles/parênquima: opacidades tênues |
2. **Alinhamento com a legenda (ponto crítico).** `ViewerPane` desenha as máscaras sobre `image.image_png_b64`, a
   imagem **normalizada** pela análise (polaridade e `rot90` corrigidos); `render.png` devolve o arquivo original. O
   filtro tem de agir sobre a normalizada: parâmetro `source=original|analysis` (padrão `original`); `analysis` lê o
   artefato `rx_norm_<instance_id>.png` gravado na análise (gancho em `api/analysis.py::_analyze_images`:
   `store.put_artifact`); sem artefato → 409 pt-BR "analise o estudo primeiro". O artefato é PHI: mesma política de
   retenção/exclusão do estudo (P1) e mesmo `MEDLENS_API_TOKEN`; nada de PHI em `usage_log`.
3. Endpoint: `GET /api/instances/{id}/render.png?wc=&ww=&filter=&strength=&sigma=&source=` (sem `filter` = idêntico ao
   atual); filtro desconhecido → 422 com a lista válida; `GET /api/rx/filters` → specs. Não expor no `medlens-api`.
4. `docs/CONTRACTS.md`: endpoint + tabela + nota "realce visual; não altera medidas nem segmentação; pode criar
   artefatos (halo, ruído); não é evidência diagnóstica".
5. Frontend: `renderUrl(id, opts)` com sobrecarga compatível com a assinatura posicional testada; `listRxFilters()`;
   `filters.ts` com fallback local idêntico à tabela; controle **"Filtros"** em `RXViewer` (select + dica via
   `title`/`aria-describedby`; slider "Intensidade" quando houver parâmetro; "Original"; alvo de toque ≥ 44 px;
   conferir 390 px); texto fixo "Realce visual para estudo — não altera as medidas; pode gerar artefatos.";
   `ViewerPane` troca só o `src` do `<img>` (canvas de máscaras, `labelLayout` e medidas intocados); manter a imagem
   anterior enquanto carrega; em erro, voltar ao original com aviso. Filtros **não** afetam a imagem enviada à IA.
6. Testes — backend `test_rx_filters.py`: forma/dtype; `none` identidade; `invert` involutivo; degrau sintético
   responde mais na borda (`edges`/`sobel`/`gradient`); `log` com pico no centro de disco pequeno; `clahe` aumenta
   contraste local; imagem constante sem NaN; endpoint 200/404/409/422 e retrocompatibilidade. Frontend
   `filters.test.tsx`: lista com dicas; "Bordas" muda o `src` para `filter=edges&source=analysis`; canvas permanece;
   "Original" restaura; `client.test.ts` cobre as duas assinaturas.
7. Verificação visual: painel dos 9 filtros para 1 JSRT (dev) e 1 IU com pneumotórax; conferir (Read) que cada dica
   descreve o que aparece; **a dica nunca promete detecção**. Playwright 390 e 1440, claro/escuro.

Aceite: suíte e build verdes; p95 do filtro < 1 s em 2048² (5 imagens, anotar); legenda alinhada em imagem invertida e
em imagem rotacionada pela análise (teste de integração). Riscos: desalinhamento (item 2); PHI em artefato; webp/RGBA.

---

### Lote B0 — Cache IU completo

Hoje o cache é 800 estudos aleatórios (13 derrames). `backend/bench/rx_round2.py` (entrou no snapshot `db0bfbd`,
escrito antes de eu conhecer os splits congelados) define um split IU 70/30 próprio: **contradiz `splits.json` e deve
ser reescrito** — remover `split_of`; IU inteiro = dev; folds de CV por estudo (`sha1(group) % 5`); Europe PMC via
`bench.splits` depois de registrada. Manter o resto: `analyze_image` sem tags com modelo, gravando por imagem
vista/região/medidas/escores + máscaras e imagem a 384 px (`load_npz`) para desenhar regras offline. Amostra
enriquecida fixa: todos os estudos com rótulo-alvo (derrame, seio costofrênico, pneumotórax, consolidação, hemicúpula,
cardiomegalia, atelectasia, congestão) + 600 `rx.normal` + 300 outros anormais = 1.759 estudos / 3.415 imagens
(contado nesta sessão). Custo ≈ 3.415 × ~5 s / 4 CPU ≈ 1 h 15. Aceite: ≥ 95% `ok`; contagens por rótulo no log.

---

### Lote B — Alertas e regras do tórax frontal (tudo "IU dev, CV por estudo")

Ferramenta `bench/rx_rules_eval.py`: agrega por estudo usando **as nossas vistas** (só `chest` + PA/AP detectados; estudo
sem frontal = "sem predição", contado à parte), chama o código de produção (nada de regra duplicada no bench) e
imprime sens/espec/AUC com IC por CV. Negativos em duas colunas: `rx.normal` e "anormais sem o alvo".

**B1. Recalibrar com N maior.** Rerodar `calibrate_rx`/`tune_rx_thresholds` no cache B0 (esperado ≈ 140 estudos com
derrame, ≈ 145 consolidação, ≈ 350 cardiomegalia, ≈ 27 pneumotórax). Manter o desenho (isotônica + zonas a 90% de
espec.) — só os pontos mudam. Acrescentar: (i) curva de pneumotórax se ≥ 20 positivos (senão continua "sem curva, nunca
afastado"); (ii) T4 pendente: ensemble dos pesos por dataset do TXRV vs `all` por AUC em CV — adotar só se ganhar
≥ 0,02 de AUC em ≥ 2 alvos sem perder em nenhum; (iii) agrupar Consolidation/Pneumonia/Lung Opacity num achado exibido.
Metas (CV): ECE ≤ 0,05 com limite superior do IC ≤ 0,07; sens. "sugestivo" ≥ 0,70 (derrame, cardiomegalia), ≥ 0,55
(consolidação/atelectasia) a espec. 0,90 ± 0,02; positivos em "não sugerido" ≤ 5%. Externo fraco (Europe PMC tórax
frontal, teste, 1 execução): só descritivo.

**B2. Derrame/seio costofrênico por geometria.** Medir a AUC de cada feature isolada antes de combinar:
(1) profundidade do seio (ponto mais baixo do terço lateral → ápice da cúpula, / altura pulmonar); (2) canto truncado
(fração da máscara no retângulo ínfero-lateral 20% × 15%) e inclinação do contorno inferior no terço lateral (menisco);
(3) assimetria de altura pulmonar D×E; (4) brilho numa faixa de 4–6% da altura logo abaixo/lateral ao canto vs
parênquima do terço médio; (5) distância da borda lateral da máscara ao envelope convexo dos pulmões na metade
inferior. Combinar ≤ 3 features (≤ 4 coeficientes em `bench/tuning/rx_effusion_rule.json`). Ver overlays de 10 FN e
10 FP antes de fechar. **Portão:** substitui a regra rebaixada só se, em CV, AUC ≥ 0,80, sens. ≥ 0,50 a espec. ≥ 0,90
**e** somar ao escore Effusion (bootstrap pareado). Senão, documentar o negativo e manter `costophrenic_demoted`.
Hemicúpulas: ápice = mediana dos 20% mais altos do contorno inferior no terço médio-lateral; limiares pelo percentil 97
dos normais; não emitir com rotação marcada; disparo em normais ≤ 5%. (Se G-A for adotado, repetir B2 com as máscaras
novas antes de fixar limiares — coordenar.)

**B3. "Sem alertas" em exames normais, sem esconder achados.** (1) Contar por código em quantos `rx.normal` cada achado
dispara. (2) Limiar de cada regra geométrica = percentil 95–97,5 dos normais; técnica vira observação
(`severity="normal"`, visível). (3) Métrica nas duas direções na mesma tabela: fração de `rx.normal` sem achado
`abnormal`/"sugestivo" (meta ≥ 0,75; linha de base a medir no B0) **e** fração de estudos-alvo em que nada aparece
(não pode subir mais que 0,02). O laudo continua sem a palavra "normal".

**B4. ICT: PA × AP e faixa limítrofe.** (1) ROC do ICT de modelo: sens/espec em 0,47/0,50/0,53/0,55 e no corte de
espec. 0,90 — tabela para a decisão do dono; cortes em `rx_thresholds.json` (troca de 1 linha), **sem mudar o corte
sem a decisão**. (2) Viés: no dev de JSRT/Montgomery, largura torácica pelo envelope no nível das cúpulas e correção
da borda esquerda (`RX-HEART-MASK-NOTA`); adotar só se |viés| ≤ 0,01 sem piorar o MAE; confirmar 1 vez no teste.
(3) AP com tag → limítrofe 0,55–0,60, aumentado > 0,60, sempre "AP magnifica; confirmar em PA" (coerente com
`ficha.py`); sem tag: "frontal (PA assumida)". Heurística de escápulas: se marcar > 10% dos normais como AP ou reduzir
a sensibilidade de cardiomegalia, remover (gancho em `analyze.py`). (4) ICT + escore calibrado com discordância
explícita. Metas (CV): "limítrofe ou aumentado" sens. ≥ 0,75 a espec. ≥ 0,85; "aumentado" espec. ≥ 0,95.

Testes: `test_rx_findings_r6.py`; ajustar `test_rx_calibration.py`, `test_rx_ficha.py`, `test_rx_laudo*.py`,
`test_rx_validator_qualitative.py` se algum código/rótulo mudar (grep `rx.model.`, `rx.cardiomegaly`, `costophrenic`
em `app/rx`, `app/llm`, `frontend/src`). Riscos: vazamento IU; rótulo positivo-apenas; sobreajuste geométrico;
termo novo exige fonte verificada em `knowledge/rx_report_sources.yaml`.

---

### Lote C — 3D em pares reais e integração do perfil

**C1. Taxa real de 3D (sem treinar nada).** `bench/rx_recon_iu.py`: 200 estudos IU com 2 imagens (dev; mede *pipeline*,
não classificador), análise sem tags, par pelas **nossas** vistas, `reconstruct` pelo caminho da API. Funil com IC:
estudos → par detectado → sem exceção → GLB com ≥ 4 malhas e razões de volume plausíveis → nº de estruturas
"estimativa de 1 incidência". Classificar falhas por etapa. `data/bench/rx/iu.jsonl` (80 estudos, pareamento por
metadado) serve só de "antes". Depois: (a) perfis que viram `OTHER`: ajustar a classificação com **perfis IU rotulados
à mão** (60 existentes + 60 novos, metade ajuste, metade conferência) — nunca no PAX-Ray local; (b) traduzir o 422 em
inglês (pendência D3). Metas: 3D montado em ≥ 0,90 dos pares detectados (N ≥ 100); par detectado em ≥ 0,85 dos estudos
com 2 imagens; 36/40 sintéticos sem regressão (1 execução).

**C3. Landmarks do CXAS para alinhar PA × perfil (só com `MEDLENS_RX_CXAS=1`).** `cxas_runner.py` hoje devolve só
máscaras; acrescentar a chamada ao `LandmarkDetector` (carina, ápices, cúpulas, níveis costais) e devolver no JSON.
`recon3d`: registro vertical perfil→frontal por carina + ápice + cúpulas quando os landmarks existirem nas duas
incidências (hoje: extensão das máscaras); sem landmarks, caminho atual. Subproduto para o lote B (só leitura, não
editar `measure.py` aqui): nível costal da cúpula como medida de inspiração — entregar como patch ao orquestrador.
Aceite: nos pares IU de C1, erro de alinhamento (diferença de altura relativa carina/cúpula entre as incidências após
o registro) menor que o do método atual em ≥ 70% dos pares; latência adicional anotada. Mesmo bloqueio de licença do CXAS.

**C4. Verdade 3D sintética para o `recon3d` (só bench; nada no runtime).** `bench/recon3d_drr.py`*: TC de tórax aberta
(conferir licença do conjunto antes; candidatos no `docs/research/repos_rx.md` §2) → DiffDRR (MIT) em 0° e 90° →
TotalSegmentator (Apache-2.0; conferir licença dos pesos da tarefa) dá pulmões/coração/aorta/traqueia/coluna 3D →
comparar com as malhas do `recon3d` (Dice volumétrico após alinhar por caixa, razão de volumes, distância de
superfície). N alvo 20–30 TCs; registrar a fonte em `splits.json` como `external_test`. Pesado para CPU (DRR 256²):
pode rodar no mesmo Colab do lote G (`notebooks/recon3d_drr_eval.ipynb`). Sem meta de aprovação nesta rodada — é a
primeira medida quantitativa do 3D; reportar com a ressalva "sintético, não RX clínico; aproximação, nunca TC".

**C2. Estruturas reais no perfil.** Caminho principal = modelo **G-B** (lote G), ligado só se passar o portão de G8.
Tarefas deste lote: adaptar `recon3d` para usar aorta/traqueia/esterno de modelo quando existirem (hoje estimativas),
manter rótulo "estimativa" no que continuar prior, e repetir C1 com G-B ligado (antes × depois do funil e da fração de
estruturas estimadas). Alternativa já pronta e bloqueada por licença: CXAS (`MEDLENS_RX_CXAS=1`); fechar o T0 pendente
(licenças dos encoders e do MIMIC-CXR) num parecer curto para o dono. Se G-B falhar no real: manter estimativas (estado
atual, honesto) e documentar.

---

### Lote D — Regiões além do tórax

Dados: `europepmc_rx` (2.346 figuras; chest 1.399, extremity 370, abdomen 196, skull_head 143, pelvis_hip 101,
spine 61) depois de registrada em `splits.json`; rótulo fraco (legenda; painéis/setas; às vezes TC/RM).
1. Linha de base: matriz de confusão do caminho atual sem tags no **dev** + taxa de `out_of_scope`.
2. Verdade forte pequena: rotular à mão 90 figuras do **teste** (15 por região; imagem vista antes da predição;
   descartar não-radiografias/painéis, anotando quantas) — único número de região que vale como teste.
3. `app/rx/region.py`: features baratas a 128–256 px (as da PSPNet em `view.model_features`, razão de aspecto, fração de
   fundo, perfis de brilho, simetria, cristas ósseas) → logística multinomial/árvore rasa treinada no dev, parâmetros em
   `bench/tuning/rx_region.json` (sem sklearn em produção, sem ids). Macro-F1 dev (CV) < 0,75 → embeddings congelados
   do DenseNet + logística. Probabilidade < 0,5 → `other` + "região não reconhecida com segurança".
4. Integração só no ramo `nochest` de `view.detect_view_region` e em `scope.py`; tórax continua pela PSPNet; tag DICOM
   continua mandando (conflito tag × imagem já existe). **Não** ligar no `medlens-api` (decisão do dono).
5. Descrição honesta por região, **sem achado novo** (política (d) de `abdome_spec.md`): abdome — mapa de gás,
   distribuição central × periférica, lúmen em mm só com spacing; "ar livre" não vira achado; ossos — máscara óssea +
   região + "alinhamento e corticais devem ser avaliados visualmente (filtros Bordas/Janela óssea)".
6. Fora desta rodada, registrados como próximos (ver §4): MedSAM (Apache-2.0) para "delimitar estrutura" por caixa em
   não-tórax (`rx/seg_prompt.py`, lento em CPU: 10–30 s no encoder); `ianpan/bone-age` (Apache-2.0) como `rx/msk.py`
   de ensino; RAD-DINO como sonda linear de região se o item 3 não bastar (licença "pesquisa" → decisão do dono).
Metas: 90 manuais ≥ 0,85 (IC inferior ≥ 0,76); teste por legenda ≥ 0,80; tórax sem regressão (JSRT 100%, IU manual
≥ 0,95, PAX-Ray PA 0,99); nenhuma figura não-tórax com achado torácico; tempo em não-tórax +20% no máximo.

---

### Lote E — Bench e documentação

1. `rx_bench.py`: `--models onnx`; `run_iu` pareia por vistas previstas (manter coluna "por metadado"); seção IU
   rotulada "dev (CV)"; região por split; ajustar `tests/test_bench_rx.py`.
2. Rerodar: masks completo (PSPNet × ONNX × heurística), IU (cache B0), calibração, gate fora de escopo (pendente desde
   R2), regiões; comandos exatos no log.
3. `docs/benchmarks/rx.md`: manchete antes × depois com colunas "dev (CV)", "teste" (só JSRT/Montgomery/Shenzhen teste,
   PAX-Ray, 90 manuais) e "externo fraco"; N e IC em toda linha.
4. `trilha_r6_*_log.md` por lote (inclusive negativos), `RETOMADA.md`, `README.md`, `docs/RX-ONNX-MODELOS.md`,
   `docs/MODELOS-DESCRICAO-COMPLETA.md` se algum código de achado mudou.

### Lote F (opcional, só bench) — Métrica objetiva do laudo

`backend/bench/report_eval.py`*: comparar a descrição/laudo gerados (determinístico e IA) com os laudos do IU (dev):
F1 por rótulo com o CheXpert labeler (MIT, regras) e RadGraph-F1 (MIT); CheXbert só depois de ler a licença. Texto do
IU fica local; ao provedor de IA só vai o que a política atual já permite (texto anonimizado, sem imagem por padrão).
Arquivos exclusivos: o próprio script + `tests/test_report_eval.py`* (com textos sintéticos). Sem meta: primeira linha
de base; ressalva de estilo (laudo IU ≠ nosso laudo; usar F1 por rótulo). Independente dos demais lotes.

## 3. Decisões que só o dono toma

1. Pesos treinados com dado CC BY-NC (PAX-Ray++): aceitar uso não comercial? Qual variante de G-A vai ao `medlens-api`
   (`frontal-open` recomendado) e onde hospedar pesos (HF privado/Drive; nunca no git).
2. Pediatria: obter conjunto pediátrico com máscaras para validar; até lá ICT pediátrico desligado.
3. Credencial PhysioNet/Kaggle (VinDr-CXR, BRAX, VinBigData) para teste externo de alertas.
4. Faixa cinzenta do ICT (0,47–0,53) — B4 entrega a tabela.
5. Registrar `paxray_train`/`paxray_val`/`europepmc_rx` em `splits.json`.
6. CXAS: usar como professor da destilação e/ou ligado direto no perfil (card MIT + "research use only"; encoders a verificar).
7. Região automática no `medlens-api` (aviso de divergência ou nada).

## 4. Repositórios externos (triagem do orquestrador: `docs/research/repos_rx.md` — ler lá licenças e vereditos)

| Repositório | Veredito | Onde entra neste plano |
|---|---|---|
| robocorp/example-x-ray-image-processing | demo de filtros `scipy.ndimage` | Lote A (só inspiração, citado) |
| CXAS (ConstantinSeibold/ChestXRayAnatomySegmentation) — já opcional | estender | G0 (professor), G-A/G-B (destilação), C3 (landmarks), C2 (alternativa direta) |
| DiffDRR (MIT) + TotalSegmentator (Apache-2.0) | adotar só em bench | C4 (verdade 3D sintética); também gera pares PA+perfil com rótulo limpo para G-B |
| RadGraph + CheXpert labeler (MIT) | adotar em bench | Lote F |
| MedSAM (Apache-2.0) | adaptar depois | D.6 (não-tórax por caixa) — próxima rodada |
| ianpan/bone-age (Apache-2.0) | adotar depois | D.6 (`rx/msk.py`, ensino) — próxima rodada |
| RAD-DINO | adaptar se preciso | D.3 plano B (licença "pesquisa") |
| ianpan/chest-x-ray-basic | **sem licença** | só comparação offline de `view.py`/segmentação; nunca distribuir nem destilar |
| CheXmask-U / HybridGNet (GPL-3) | só ideia | não importar; incerteza de contorno como ideia de QC do ICT |
| Saurabh-66/2D-X-ray-to-3D-Bone-Reconstruction, shree-aru/xray-3d-converter, SAX-NeRF, VoxelRadAI_Terminal | pular (sem licença / pseudo-profundidade / exige dezenas de projeções calibradas / só UX) | nada; o 3D continua casco visual + prior, nunca apresentado como TC |

## 5. Estado deixado por esta sessão de planejamento

- `backend/bench/rx_round2.py`: escrito por mim antes da troca de papéis e **já commitado pelo snapshot `db0bfbd`**
  (não por mim). Não é usado por nada; contém um split IU 70/30 que contradiz `splits.json` → reescrever no lote B0
  antes de qualquer uso. Um `.npz` de teste de fumaça ficou em `data/bench/rx_round2/npz/` (git-ignorado).
- Nenhum código de aplicação alterado. Processo de terceiros em execução ao escrever: `python -m bench.rx_bench
  --source iu --limit 80 --workers 3 --models on` (cache `data/bench/rx/iu.jsonl`).

## Decisões do dono (2026-12-16)
1. **Licenças não comerciais aceitas**: o MedLens é de **uso pessoal e ensino**. Pesos/derivados treinados em PAX-Ray++ (CC BY-NC), Shenzhen (CC BY-NC-SA), IU (CC BY-NC-ND, só avaliação) e destilados do CXAS (uso de pesquisa) podem ser usados nesse escopo. Cada `.onnx` leva model card com as licenças herdadas; qualquer uso comercial exige revisão.
2. **Faixa cinzenta do ICT (0,47–0,53)**: definir com base em pesquisa bibliográfica (trilha de pesquisa em andamento → `docs/research/ict_faixa_cinzenta.md`).
3. **Validação pediátrica**: autorizado montar conjunto de validação pediátrico (trilha em andamento → `docs/research/rx_pediatria_validacao.md`); o modo pediátrico continua bloqueado para segmentação/ICT até a avaliação.
