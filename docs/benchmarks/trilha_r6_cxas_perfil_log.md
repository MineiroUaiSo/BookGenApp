# Trilha R6 — perfil com CXAS (e aorta/traqueia do CXAS no frontal) — 2026-12-16

Ferramenta de apoio/ensino; não é dispositivo médico. CXAS = modelo de pesquisa (MIT, "research use only"), atrás de
`MEDLENS_RX_CXAS=1` (desligado por padrão). Nenhuma imagem saiu da máquina; overlays só em scratch (não versionados).

## Motivação
O dono não gostou da análise do perfil: coração, coluna, esterno e traqueia eram estimativas geométricas (faixas e
elipse-prior). Evidência para trocar: `trilha_r6_G0_log.md` (CXAS em 20 perfis reais IU: coração 20/20, coluna 20/20,
esterno 20/20, traqueia 19/20, aorta ≈ 18/20) + checagem visual do orquestrador em 2 perfis pediátricos reais.

## O que mudou (`backend/app/rx/analyze.py`, `backend/app/rx/seg_cxas.py`)
**Perfil, CXAS ligado:**
- coração, aorta (arco + descendente), traqueia, coluna e esterno vêm do CXAS (`origin="cxas"`, confiança 0,7),
  **substituindo** os priors geométricos (a marca "estimativa geométrica" sai). Campo pulmonar e diafragma continuam do
  MedLens (sinal de imagem). Exige coração **e** coluna no CXAS; senão nada muda (heurística como antes).
- `cardiomediastinum` não entra: no perfil sobrepõe coração + aorta e só polui o overlay.
- Hemidiafragmas do CXAS **não** entram no perfil (convenção de TC: passam por trás da cúpula e duplicam o diafragma do
  MedLens). Clavícula/escápula/costelas continuam só preenchendo, como antes.
- **Corte torácico** (opção escolhida: cortar, não rotular "coluna lombar"/"aorta abdominal" à parte): coluna e aorta
  são cortadas 2% da altura abaixo do **recesso costofrênico posterior** (≈ T12/L1, onde a aorta cruza o diafragma) =
  linha mais baixa do campo pulmonar **do lado da coluna** (o campo do MedLens às vezes escorre pela parede abdominal
  anterior; esse vazamento não abaixa o piso). O CXAS de perfil devolve pulmões vazios, então o piso vem do campo do
  MedLens. Sem campo pulmonar não há corte, e `quality["segmentação"]` diz isso. Motivo: um perfil de tórax descreve
  coluna torácica e aorta torácica; um rótulo lombar/abdominal à parte seria sobre um trecho só parcialmente no filme.
- **Orientação**: o lado da coluna passa a ser o do CXAS (centróide da coluna × esterno e × coração; precisa ≥ 10% da
  largura de separação e as duas referências concordarem). Ele prevalece sobre as pistas de sinal (incertas ou
  discordantes) e sobre a tag `PatientOrientation` (divergência vira nota "confira a tag"). Texto:
  "coluna à X da imagem (CXAS: coluna x esterno)".
- Pediatria: usado também (sem medidas derivadas do perfil), com a ressalva "CXAS treinado em adultos: em crianças só
  conferido visualmente". ONNX continua nunca em criança.
- O CXAS roda **uma vez** por imagem (o resultado é reaproveitado no preenchimento; se falhar, não tenta de novo).

**Frontal, CXAS ligado:** aorta e traqueia do CXAS substituem as da PSPNet/heurística (PAX-Ray++ Dice aorta 0,90 × 0,18;
traqueia 0,86 × 0,59; `trilha_r2_cxas_log.md`). Pulmões e coração continuam da PSPNet nos adultos (ICT calibrado nelas).
O desvio traqueal passa a ser medido na traqueia do CXAS. Criança: só dentro do portão pediátrico existente (≥ 60 meses
+ PA declarada); fora dele nada muda. Não se aplica quando o backend ONNX está ativo.

Testes (stubs, sem CXAS real): `backend/tests/test_rx_cxas_lateral.py` (16).

## Dice no PAX-Ray++ — perfis (antes × depois)
Dados: `data/datasets/rx_masks_other`, LATERAL, **40 imagens** (semente 0 sobre os ids ordenados). GT = pseudo-rótulo
projetado de TC em radiografia **sintética**; o CXAS foi treinado no PAX-Ray++ (os 800 ids são do split de teste
oficial, mas não há garantia de que os volumes não foram vistos) → o "depois" é **otimista** e não vale para filmes
reais (para estes, a evidência é o julgamento visual do G0). "Antes" = `analyze_image` modo modelo (PSPNet + heurística
do perfil), CXAS desligado; "depois" = mesmo caminho com CXAS ligado (máscaras do CXAS geradas pelo `cxas_runner.py`
em lote, CPU, e injetadas no `seg_cxas.segment` — mesma entrada que o app enviaria, imagem 512 px). Estrutura ausente =
Dice 0. Média [IC95 bootstrap], n = 40:

| estrutura | antes (app, CXAS desligado) | depois (app, CXAS ligado) | CXAS cru (sem corte torácico) |
|---|---|---|---|
| coração | 0,545 [0,464–0,623] | **0,949 [0,942–0,955]** | 0,949 |
| coluna | 0,257 [0,176–0,343] | **0,843 [0,820–0,863]** | 0,936 [0,933–0,940] |
| esterno | 0,203 [0,136–0,272] | **0,885 [0,875–0,893]** | 0,885 |
| traqueia | 0,053 [0,021–0,091] | **0,879 [0,863–0,893]** | 0,879 |
| aorta | 0,000 (não produzida) | **0,842 [0,826–0,857]** | 0,899 [0,886–0,911] |

Orientação (lado da coluna; verdade = coluna × coração no GT): antes 23/40 certas, **16 incertas**, 1 errada; depois
**40/40 certas**. Estruturas do CXAS presentes em 40/40. Em 4/40 o MedLens não achou campo pulmonar → sem corte
torácico (declarado). A perda de coluna/aorta em relação ao CXAS cru (−0,09 / −0,06) é o trecho lombar/abdominal que o
GT de TC inclui e que o corte remove de propósito (conferido nos overlays: o corte cai no recesso posterior, sem
amputar coluna torácica, exceto onde o campo pulmonar do MedLens já está errado).

Tempo: CXAS de perfil ≈ 3 s/imagem com a máquina livre (G0); nesta rodada, com a CPU compartilhada (carga 7–12 em
4 núcleos), 60–80 s/imagem.

Reprodução (scripts em scratch, não versionados; a lógica é a de `bench/cxas_bench.py` restrita ao perfil):
`cxas_runner.py --view lateral --device cpu <40 imagens>` → máscaras; `analyze_image(img, id, _fake_ds("LATERAL"),
use_model=True)` com `MEDLENS_RX_CXAS=0` e com `seg_cxas.segment` devolvendo as máscaras em cache; Dice via
`bench.rx_bench.dice_iou`.

## recon3d
`reconstruct()` num par IU real (CXR1000_IM-0003, PA + perfil, CXAS de verdade via subprocesso): perfil com
`lung_field`/`diaphragm` (MedLens) + `heart`/`aorta`/`trachea`/`spine`/`sternum` (CXAS); orientação "coluna à direita
da imagem (CXAS: coluna x esterno)"; reconstrução por visual hull concluída (GLB 13,4 MB, 18 malhas). O recon3d usa a
coluna do perfil para achar o lado posterior — agora é uma coluna segmentada, não uma faixa-prior. Overlay conferido:
coração anteroinferior, arco + descendente, coluna e aorta cortadas no recesso posterior, esterno anterior, traqueia.
A máscara de coluna do CXAS é larga (inclui elementos posteriores), como já anotado no G0.

## Pendências
- Medir no par real do recon3d o ganho quantitativo (bench `backend/bench/recon3d_gt/` é de outro agente).
- Sem GT de radiologista em perfil real: o número acima é sintético; a evidência real continua visual (G0, n = 20 + 2).
