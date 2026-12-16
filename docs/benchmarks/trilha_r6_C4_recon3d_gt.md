# Trilha R6, pacote C4: verdade 3D sintética para o `recon3d` (PA + perfil)

Data: 2026-12-16. Branch `claude/ecg-rx-ai-reader-nd20rs` (sem commit meu; o orquestrador mescla). ECG fora de escopo.
É só bancada: nada mudou no runtime (`analyze.py`, `recon3d/`, `seg_model.py`, `schemas.py`, `findings.py` intocados).
**Ressalva que vale para todos os números:** é sintético (DRR de TC, adultos de 43 a 76 anos), não é RX clínico. O 3D
continua sendo uma aproximação para ensino, nunca uma TC.

## 1. Dados e licenças

| item | fonte | licença | uso |
|---|---|---|---|
| 16 TCs com rótulos 3D | TotalSegmentator v2 (Wasserthal et al., Radiol AI 2023), Zenodo 10047292, lido pelo espelho HF `YongchengYAO/TotalSegmentator-CT-Lite` (o Zenodo devolveu 403 neste ambiente) | **CC BY 4.0** | verdade 3D e fonte dos DRR |
| template torácico | BodyParts3D (npz já existente, `backend/proto/data/`) | CC BY-SA 2.1 JP | método "template" |
| figuras em `docs/benchmarks/recon3d_gt_fig/` | derivadas das TCs acima | CC BY 4.0 (atribuição na própria figura) | ilustração |

Seleção (`bench/recon3d_gt/fetch.py`, determinística): split oficial **test** do TotalSegmentator, estudo com tórax,
pulmões inteiros no campo (sem tocar o 1º/último corte nem a borda axial) e coração, aorta, traqueia e esterno
presentes. Foram lidos 18 candidatos em ordem; 2 caíram por pulmão truncado em z. N = 16 (8 homens, 8 mulheres; idade
mediana 62,5). O download foi feito por requisições de faixa HTTP dentro dos zips, sem baixar os 22 GB: 437 MB em
`data/bench/recon3d_gt/` (git-ignorado). Registrado em `bench/splits.json` como `totalseg_recon3d_gt`
(`external_test`, ids `totalseg:<id>`). Nada foi ajustado com estes casos.

Rótulos usados para a verdade: pulmão D (lobos 12–14), pulmão E (10–11), coração (51), aorta (52), traqueia (16),
coluna (vértebras 26–50), esterno (116), costelas E (92–103) e D (104–115). Tudo recortado às linhas da imagem: do
ápice pulmonar menos 45 mm até a base mais 30 mm; colunas até 40 mm além da borda lateral dos pulmões.

## 2. Método

1. **DRR** (`drr.py`): projeção paralela (numpy, sem magnificação nem espalhamento) da atenuação linear
   (μ = 0,02 mm⁻¹ × (1 + HU/1000), com realce ósseo acima de 150 HU). A mesa é removida pelo maior componente conexo
   do corpo. A PA é exibida com a direita do paciente à esquerda do observador; o perfil, com a frente à esquerda e a
   coluna à direita. Spacing de 0,75 mm/px (voxel de 1,5 mm, ampliado 2x), passado ao `RXImageAnalysis`.
2. **Condições de entrada:**
   - *ideal (oráculo)*: projeções exatas dos rótulos nas duas incidências, com pulmões D e E separados também no
     perfil. É o limite superior.
   - *ideal realista*: o mesmo, mas o perfil é dado como um leitor o veria: pulmões fundidos em `lung_field`, sem
     costelas.
   - *PA real + perfil ideal*: a PA vem do nosso pipeline 2D e o perfil é o ideal realista. Serve para isolar o erro
     da PA.
   - *pipeline real*: `app.rx.analyze_image` sobre os dois DRR, com DICOM sintético (ViewPosition PA ou LL,
     BodyPartExamined CHEST, PixelSpacing). Sem as tags, a PA saiu `OTHER` e o perfil saiu abdome.
3. **Métodos:** `hull` = `app.recon3d.reconstruct` sem a flag (casco visual atual). `template` =
   `proto_adapter.reconstruct_template`. `template_ef` = o que a flag `MEDLENS_RECON3D_TEMPLATE=1` entrega de fato
   (template, e casco visual quando o template falha). Nesta bancada o template nunca falhou sozinho; as duas linhas
   coincidem.
4. **Comparação** (`run.py`, `metrics.py`): o GLB é lido, cada malha é voxelizada a 1,5 mm e levada ao referencial da
   TC. Há uma única translação rígida por caso, que alinha o centróide da união dos pulmões. A orientação já é
   conhecida por construção, então não há rotação. Métricas: Dice, IoU, HD95 simétrico (máximo dos dois p95) e
   distância média de superfície (MSD) em mm. O erro de volume usa o `volume_ml` que o app mostra ao usuário, contra o
   volume rotulado. O "Dice só forma" translada cada estrutura até o centróide da sua verdade, o que separa forma de
   posição. IC 95% por bootstrap sobre casos (2.000 reamostragens). Estrutura ausente: entra como n/N nas tabelas por
   estrutura e como Dice 0 no resumo e nas comparações pareadas.

## 3. Resultados

### 3.1 Resumo (N = 16 por linha)

| condição | método | falhas (sem 3D) | Dice médio de 5 estruturas moles* [IC 95%] | erro abs. de volume dos pulmões (%) |
|---|---|---|---|---|
| ideal (oráculo) | hull | 0 | 0,66 [0,65–0,68] | 31 [29–34] |
| ideal (oráculo) | template | 0 | 0,64 [0,61–0,66] | 10 [8–11] |
| ideal realista | hull | 0 | 0,64 [0,62–0,65] | 39 [36–41] |
| ideal realista | template | 0 | 0,65 [0,62–0,67] | **7 [5–9]** |
| PA real + perfil ideal | hull | 0 | **0,62 [0,59–0,65]** | 9 [6–13] |
| PA real + perfil ideal | template | 0 | 0,53 [0,50–0,56] | 22 [19–24] |
| pipeline real | hull | **5** | 0,22 [0,15–0,30] | 20 [14–27] |
| pipeline real | template | **5** | 0,23 [0,14–0,30] | 36 [28–43] |

\*Média por caso do Dice de pulmão D, pulmão E, coração, aorta e traqueia; estrutura ausente conta 0. Tempo de
reconstrução: mediana de 1,2 a 2,9 s nos dois métodos. O `analyze_image` levou cerca de 35 s na PA e 15 a 50 s no
perfil, com 2 threads.

### 3.2 Por estrutura: ideal realista (o melhor caso alcançável com um perfil bem segmentado)

| estrutura | Dice hull | Dice template | ΔDice pareado (template − hull) [IC 95%] | HD95 hull / template (mm) | erro de volume mediano hull / template |
|---|---|---|---|---|---|
| pulmão D | 0,78 [0,77–0,80] | 0,81 [0,79–0,83] | **+0,027 [0,011–0,044]** | 27,0 / 22,5 | +41% / −2% |
| pulmão E | 0,78 [0,77–0,79] | 0,79 [0,77–0,81] | +0,016 [−0,005–0,033] | 24,8 / 22,1 | +34% / −7% |
| coração | **0,67 [0,66–0,69]** | 0,50 [0,48–0,52] | **−0,170 [−0,202 a −0,139]** (0/16 a favor do template) | 24,1 / 16,4 | +39% / −34% |
| aorta | 0,48 [0,46–0,50] | **0,65 [0,61–0,69]** | **+0,169 [0,126–0,214]** (15/16) | 26,9 / 15,6 | +103% / +8% |
| traqueia | 0,46 [0,39–0,53] | 0,46 [0,40–0,52] | 0,000 [−0,123–0,123] | 11,2 / 12,1 | +4% / +8% |
| coluna | 0,51 [0,50–0,52] | 0,52 [0,49–0,55] | +0,011 [−0,021–0,044] | 16,2 / **10,5** | +107% / **−2%** |
| esterno | 0,65 [0,63–0,68] | 0,61 [0,54–0,67] | −0,046 [−0,121–0,025] | 10,7 / 8,5 | +4% / +5% |
| costelas E | 0,06 | 0,09 | +0,029 [0,018–0,039] | 71,2 / **41,8** | +458% / +121% |
| costelas D | 0,06 | 0,10 | +0,040 [0,024–0,056] | 71,1 / **38,1** | +478% / +104% |

Na condição oráculo os resultados são parecidos. O coração do template perde de novo (−0,198; 0/16) e a aorta ganha
de novo (+0,159; 15/16). O "Dice só forma" do coração é 0,73 no hull e 0,54 no template: o template (adulto
masculino, coração de 0,35 L) subestima o coração em 34%, e a perda é de forma e tamanho, não de posição. O "Dice só
forma" da traqueia é alto nos dois métodos (0,79 e 0,71) e o Dice cru é baixo, então o erro da traqueia é de posição
antero-posterior.

### 3.3 Com a PA do pipeline real (perfil ideal)

| estrutura | Dice hull | Dice template | ΔDice pareado [IC 95%] | erro de volume mediano hull / template |
|---|---|---|---|---|
| pulmão D | **0,83** | 0,78 | −0,049 [−0,063 a −0,037] (0/16) | +1% / −22% |
| pulmão E | **0,82** | 0,75 | −0,071 [−0,086 a −0,058] (0/16) | +8% / −23% |
| coração | **0,69** | 0,43 | −0,254 [−0,278 a −0,227] (0/16) | −5% / −42% |
| aorta | 0,24 | **0,37** | +0,132 [0,071–0,184] (14/16) | −65% / −51% |
| traqueia | **0,52** | 0,33 | −0,193 [−0,253 a −0,123] | −20% / −14% |
| coluna | **0,55** | 0,46 | −0,090 [−0,127 a −0,047] | +20% / −42% |
| esterno (só perfil) | 0,29 | 0,38 | +0,092 [0,024–0,161] | −23% / −30% |

Os pulmões da PA do pipeline são menores que a projeção ideal (Dice 2D de 0,84 e 0,88; a máscara não inclui o pulmão
atrás do coração nem abaixo da cúpula). O excesso sistemático do casco visual, de +35 a 40% com máscaras ideais,
**compensa** essa perda, e o volume pulmonar do hull fica perto do real (+1% e +8%). O template, que é fiel ao volume
quando a máscara é ideal, herda o déficit (−22%). Com a PA real, **o hull ganha em todas as estruturas moles, exceto
a aorta**.

### 3.4 Pipeline real completo: o gargalo é o perfil

- O perfil do pipeline **não teve nenhuma estrutura** em 5/16 casos (31%). O `reconstruct` devolve
  `Recon3DUnavailable` (422), e nenhum dos dois métodos gera 3D nesses casos.
- Qualidade 2D contra a projeção ideal (Dice 2D médio; ausente = 0):

| incidência | pulmões | coração | aorta | traqueia | coluna | esterno |
|---|---|---|---|---|---|---|
| PA | D 0,84 [0,82–0,86]; E 0,88 [0,86–0,89] | 0,80 [0,76–0,83] | 0,18 [0,12–0,24] | 0,62 [0,48–0,74] | 0,68 [0,60–0,75] | 0 (não segmenta) |
| Perfil | campo 0,46 [0,28–0,64] (11/16) | 0,14 [0,06–0,23] | 0 | 0,03 [0,00–0,07] | 0,19 [0,10–0,30] | 0,05 [0,01–0,11] |

- Com isso, quando existe 3D, o Dice dos pulmões é 0,73 e 0,70 (hull) ou 0,68 e 0,65 (template). Coração, aorta,
  traqueia, coluna e esterno ficam entre 0,03 e 0,20, com HD95 de 70 a 175 mm. Esses números medem a falha do perfil
  2D, não a geometria 3D. O hull descarta coração, traqueia e coluna quando as linhas da PA e do perfil não se
  sobrepõem: o coração aparece em 7/16 com hull e em 11/16 com template. O template "inventa" essas estruturas a
  partir do prior, mas sem acertá-las (coração com Dice 0,15). A diferença pareada entre os métodos não é
  significativa nas estruturas moles (coração +0,027 [−0,025–0,086]), e os pulmões pioram com o template (−0,037 e
  −0,032).

### 3.5 Figuras (2 casos, CC BY 4.0)

- `recon3d_gt_fig/s0029_entradas.png`, `s0687_entradas.png`: DRR PA e perfil, com as máscaras ideais e as do
  pipeline. No perfil, o pipeline produz coração e traqueia mal posicionados.
- `recon3d_gt_fig/s0029_3d.png`, `s0687_3d.png`: TC-verdade × casco visual × template, nas condições ideal realista
  e pipeline real (vista oblíqua anterior).
- `recon3d_gt_fig/s0029_cortes.png`, `s0687_cortes.png`: cortes coronal, axial e sagital pelo coração, com a verdade
  preenchida e os contornos de cada método (hull em linha cheia, template tracejado). Mostram o pulmão do hull em
  superelipse "inchada" e a aorta do hull como um bloco único que junta ascendente e descendente.

## 4. Recomendação sobre `MEDLENS_RECON3D_TEMPLATE`

**Não ligar por padrão como substituto global.** Motivos medidos:

1. Com a PA real do app, o template piora pulmões (−0,05 e −0,07 de Dice; 0/16 casos a favor), coração (−0,25;
   0/16), traqueia e coluna, e subestima o volume pulmonar em 22%.
2. Com o pipeline completo não há ganho significativo, porque o gargalo é o perfil 2D: 31% sem 3D, coração no perfil
   com Dice 2D de 0,14.
3. O coração do template é sistematicamente pequeno (−34% de volume mesmo com máscaras ideais) e nunca venceu o hull
   (0/16 em todas as condições com perfil válido).

**Ligar por estrutura (híbrido), se alguém implementar**, nesta ordem:

- **Aorta pelo template.** Foi a única vitória robusta em todas as condições com perfil válido: Dice +0,13 a +0,17,
  14 a 15 em 16 casos, HD95 de 27 para 16 mm, erro de volume de +103% para +8%. O hull gera um bloco que funde aorta
  ascendente, arco e descendente.
- **Costelas pelo template.** O Dice continua ruim nos dois (≤ 0,12; estrutura fina), mas o HD95 cai de 71 para cerca
  de 40 mm e o volume de +460–1000% para +110%. O hull trata costelas como um sólido.
- **Coluna pelo template, só para volume e superfície.** O Dice é igual, o HD95 é 5 a 6 mm melhor e o volume vai de
  +107% para −2%, mas apenas com perfil ideal. Com a PA real, perde (−0,09).
- **Hull para pulmões, coração, traqueia e esterno.**
- Pré-requisito: as duas reconstruções precisam do mesmo referencial (hoje o hull centra pela grade e o template pela
  linha média da coluna). O híbrido não foi medido diretamente aqui: cada método foi alinhado pelos seus próprios
  pulmões.

**Prioridade real para o 3D:** a segmentação do perfil (C2, modelo G-B). Com perfil ideal, os dois métodos chegam a
Dice de 0,78 a 0,81 nos pulmões e 0,67 no coração (hull). Com o perfil atual, chegam a 0,22–0,23 de média e 31% sem
3D. Melhorar o perfil vale muito mais do que trocar o método 3D.

Observações para o texto mostrado ao usuário: com máscaras perfeitas, o volume pulmonar do hull superestima 30 a 40%.
O acerto de volume com a PA real é uma compensação de erros, não fidelidade. O rótulo "estimativa" e a frase "não
equivale a TC" continuam justificados.

## 5. Limitações

- DRR paralelo e sintético: sem magnificação (a PA real tem cerca de 1,1), sem espalhamento nem grade, com contraste
  diferente do RX. A TC é feita em supino, com braços elevados e inspiração variável, enquanto o RX é ortostático e em
  inspiração profunda. As escápulas e os braços ficam em posição atípica. O pipeline 2D sofre essa mudança de domínio,
  então a condição "pipeline real" é pessimista para a PA e talvez também para o perfil. As condições ideais não
  dependem disso.
- Verdade semiautomática: os rótulos do TotalSegmentator v2 foram gerados por modelo e revisados. O "coração" da
  verdade são as câmaras e o miocárdio, e a "silhueta cardíaca" 2D inclui mais (gordura, pericárdio).
- Alinhamento só por translação, pelo centróide dos pulmões. Erros de posição relativa (traqueia antero-posterior)
  entram na métrica, e isso é intencional.
- Só adultos, de 43 a 76 anos. **Não há medida pediátrica.** O próximo passo seria Pediatric-CT-SEG (TCIA, licença a
  conferir) com o mesmo `run.py`.
- N = 16, todos de uma única instituição e de um conjunto de scanners (TotalSegmentator, Basel). Os ICs são por
  bootstrap sobre casos.

## 6. Reprodução

```bash
cd backend
pip install nibabel                                  # leitura NIfTI (só bench)
python -m bench.recon3d_gt.fetch --n 16             # ~440 MB em data/bench/recon3d_gt (range requests no HF)
MEDLENS_RX_THREADS=2 OMP_NUM_THREADS=2 python -m bench.recon3d_gt.run --save-vol   # ~3,5 min/caso, RSS < 2 GB
python -m bench.recon3d_gt.report --masks2d          # tabelas abaixo
python -m bench.recon3d_gt.figures s0029 s0687 --out ../docs/benchmarks/recon3d_gt_fig
python -m pytest -q tests/test_recon3d_gt_bench.py
```

Arquivos: `backend/bench/recon3d_gt/{__init__,fetch,drr,run,metrics,report,figures}.py`,
`backend/tests/test_recon3d_gt_bench.py` (6 testes: métricas, orientação do referencial, ponta a ponta sintético com o
hull), `backend/bench/splits.json` (fonte `totalseg_recon3d_gt`). Resultados brutos:
`data/bench/recon3d_gt/results.jsonl` (128 linhas = 16 casos × 4 condições × 2 métodos). O cache do pipeline fica em
`data/bench/recon3d_gt/pipeline/`.

## Apêndice: saída completa de `bench.recon3d_gt.report --masks2d`

### Resumo

| condição | método | casos | falhas do método | Dice médio (5 estruturas moles*) | erro vol. abs. pulmões (%) | tempo recon (s) |
|---|---|---|---|---|---|---|
| ideal (oráculo) | hull | 16 | 0 | 0.66 [0.65–0.68] | 31 [29–34] | 2.9 |
| ideal (oráculo) | template | 16 | 0 | 0.64 [0.61–0.66] | 10 [8–11] | 2.4 |
| ideal (oráculo) | template_ef | 16 | 0 | 0.64 [0.61–0.66] | 10 [8–11] | 2.4 |
| ideal realista | hull | 16 | 0 | 0.64 [0.62–0.65] | 39 [36–41] | 2.2 |
| ideal realista | template | 16 | 0 | 0.65 [0.62–0.67] | 7 [5–9] | 2.6 |
| ideal realista | template_ef | 16 | 0 | 0.65 [0.62–0.67] | 7 [5–9] | 2.6 |
| PA real + perfil ideal | hull | 16 | 0 | 0.62 [0.59–0.65] | 9 [6–13] | 1.8 |
| PA real + perfil ideal | template | 16 | 0 | 0.53 [0.50–0.56] | 22 [19–24] | 1.8 |
| PA real + perfil ideal | template_ef | 16 | 0 | 0.53 [0.50–0.56] | 22 [19–24] | 1.8 |
| pipeline real | hull | 16 | 5 | 0.22 [0.15–0.30] | 20 [14–27] | 1.7 |
| pipeline real | template | 16 | 5 | 0.23 [0.14–0.30] | 36 [28–43] | 1.2 |
| pipeline real | template_ef | 16 | 5 | 0.23 [0.14–0.30] | 36 [28–43] | 1.2 |

*Dice médio por caso de pulmão D/E, coração, aorta e traqueia; estrutura ausente conta 0.

### Entradas do pipeline real

PA: diaphragm 16/16, heart 16/16, left_lung 16/16, left_scapula 16/16, mediastinum 16/16, right_lung 16/16, right_scapula 16/16, spine 16/16, trachea 15/16, aorta 14/16, right_hilum 14/16, left_clavicle 13/16, left_hilum 13/16, right_clavicle 13/16
LAT: diaphragm 11/16, heart 11/16, lung_field 11/16, spine 11/16, sternum 10/16, trachea 7/16
incidências detectadas (PA, perfil): PA/LATERAL: 16

### Condição: ideal (oráculo)

| estrutura | método | n/N | Dice | IoU | Dice só forma | HD95 (mm) | MSD (mm) | erro vol. abs. (%) | erro vol. mediano (%) |
|---|---|---|---|---|---|---|---|---|---|
| pulmão D | hull | 16/16 | 0.81 [0.79–0.82] | 0.68 [0.65–0.70] | 0.80 [0.79–0.82] | 24.3 [21.8–27.4] | 8.5 [7.8–9.1] | 34 [30–38] | +33 |
| pulmão D | template | 16/16 | 0.81 [0.78–0.83] | 0.68 [0.65–0.71] | 0.82 [0.79–0.84] | 21.6 [18.8–24.7] | 7.1 [6.3–7.8] | 8 [7–10] | -7 |
| pulmão D | template_ef | 16/16 | 0.81 [0.78–0.83] | 0.68 [0.65–0.71] | 0.82 [0.79–0.84] | 21.6 [18.8–24.7] | 7.1 [6.3–7.8] | 8 [7–10] | -7 |
| pulmão E | hull | 16/16 | 0.80 [0.79–0.81] | 0.67 [0.66–0.69] | 0.80 [0.79–0.81] | 23.9 [21.9–25.7] | 7.6 [7.2–8.1] | 29 [27–31] | +29 |
| pulmão E | template | 16/16 | 0.80 [0.78–0.81] | 0.66 [0.64–0.68] | 0.80 [0.79–0.81] | 20.6 [18.4–23.1] | 6.6 [6.1–7.2] | 11 [9–14] | -11 |
| pulmão E | template_ef | 16/16 | 0.80 [0.78–0.81] | 0.66 [0.64–0.68] | 0.80 [0.79–0.81] | 20.6 [18.4–23.1] | 6.6 [6.1–7.2] | 11 [9–14] | -11 |
| coração | hull | 16/16 | 0.69 [0.67–0.70] | 0.53 [0.51–0.54] | 0.73 [0.72–0.74] | 23.9 [23.0–24.8] | 8.0 [7.5–8.4] | 38 [36–41] | +39 |
| coração | template | 16/16 | 0.49 [0.47–0.51] | 0.33 [0.31–0.34] | 0.54 [0.53–0.55] | 16.3 [15.4–17.3] | 5.5 [5.2–5.8] | 33 [32–35] | -34 |
| coração | template_ef | 16/16 | 0.49 [0.47–0.51] | 0.33 [0.31–0.34] | 0.54 [0.53–0.55] | 16.3 [15.4–17.3] | 5.5 [5.2–5.8] | 33 [32–35] | -34 |
| aorta | hull | 16/16 | 0.49 [0.47–0.51] | 0.33 [0.31–0.34] | 0.47 [0.45–0.50] | 27.0 [24.6–30.0] | 7.7 [7.0–8.5] | 104 [96–113] | +103 |
| aorta | template | 16/16 | 0.65 [0.62–0.69] | 0.49 [0.45–0.53] | 0.74 [0.73–0.76] | 15.6 [13.5–18.0] | 4.9 [4.3–5.6] | 10 [6–13] | +8 |
| aorta | template_ef | 16/16 | 0.65 [0.62–0.69] | 0.49 [0.45–0.53] | 0.74 [0.73–0.76] | 15.6 [13.5–18.0] | 4.9 [4.3–5.6] | 10 [6–13] | +8 |
| traqueia | hull | 16/16 | 0.52 [0.46–0.58] | 0.36 [0.31–0.42] | 0.79 [0.76–0.81] | 10.0 [8.8–11.0] | 4.0 [3.6–4.4] | 7 [4–10] | +4 |
| traqueia | template | 16/16 | 0.43 [0.36–0.50] | 0.29 [0.23–0.35] | 0.71 [0.68–0.75] | 12.6 [10.1–15.7] | 4.8 [4.0–5.6] | 11 [8–15] | +8 |
| traqueia | template_ef | 16/16 | 0.43 [0.36–0.50] | 0.29 [0.23–0.35] | 0.71 [0.68–0.75] | 12.6 [10.1–15.7] | 4.8 [4.0–5.6] | 11 [8–15] | +8 |
| coluna | hull | 16/16 | 0.52 [0.51–0.53] | 0.35 [0.34–0.36] | 0.52 [0.51–0.53] | 15.9 [15.2–16.6] | 6.5 [6.2–6.8] | 109 [106–111] | +107 |
| coluna | template | 16/16 | 0.51 [0.49–0.54] | 0.34 [0.32–0.37] | 0.59 [0.58–0.61] | 10.8 [9.9–11.7] | 3.6 [3.3–3.8] | 3 [2–5] | -2 |
| coluna | template_ef | 16/16 | 0.51 [0.49–0.54] | 0.34 [0.32–0.37] | 0.59 [0.58–0.61] | 10.8 [9.9–11.7] | 3.6 [3.3–3.8] | 3 [2–5] | -2 |
| esterno | hull | 16/16 | 0.68 [0.65–0.71] | 0.52 [0.49–0.55] | 0.83 [0.82–0.84] | 9.6 [8.5–10.5] | 3.0 [2.7–3.2] | 5 [3–7] | +4 |
| esterno | template | 16/16 | 0.60 [0.53–0.66] | 0.44 [0.37–0.50] | 0.82 [0.81–0.83] | 9.0 [7.9–10.1] | 3.5 [3.1–4.1] | 7 [5–9] | +5 |
| esterno | template_ef | 16/16 | 0.60 [0.53–0.66] | 0.44 [0.37–0.50] | 0.82 [0.81–0.83] | 9.0 [7.9–10.1] | 3.5 [3.1–4.1] | 7 [5–9] | +5 |
| costelas E | hull | 16/16 | 0.09 [0.08–0.09] | 0.05 [0.04–0.05] | 0.08 [0.07–0.08] | 66.1 [63.1–69.6] | 20.1 [19.1–21.2] | 1033 [970–1102] | +1008 |
| costelas E | template | 16/16 | 0.11 [0.09–0.12] | 0.06 [0.05–0.07] | 0.09 [0.08–0.10] | 41.1 [36.6–45.9] | 11.4 [10.3–12.5] | 117 [97–136] | +112 |
| costelas E | template_ef | 16/16 | 0.11 [0.09–0.12] | 0.06 [0.05–0.07] | 0.09 [0.08–0.10] | 41.1 [36.6–45.9] | 11.4 [10.3–12.5] | 117 [97–136] | +112 |
| costelas D | hull | 16/16 | 0.09 [0.08–0.10] | 0.05 [0.04–0.05] | 0.08 [0.07–0.09] | 65.1 [61.8–68.6] | 19.7 [18.6–20.8] | 1023 [968–1086] | +1008 |
| costelas D | template | 16/16 | 0.12 [0.11–0.14] | 0.07 [0.06–0.07] | 0.09 [0.07–0.10] | 36.7 [33.3–40.4] | 10.1 [9.3–10.8] | 109 [87–131] | +102 |
| costelas D | template_ef | 16/16 | 0.12 [0.11–0.14] | 0.07 [0.06–0.07] | 0.09 [0.07–0.10] | 36.7 [33.3–40.4] | 10.1 [9.3–10.8] | 109 [87–131] | +102 |

#### Pareado template_ef − hull (ideal (oráculo)), Dice, ausente = 0

| estrutura | Δdice médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull |
|---|---|---|
| pulmão D | 0.002 [-0.015–0.018] | 10/16 |
| pulmão E | -0.007 [-0.029–0.011] | 11/16 |
| coração | -0.198 [-0.229–-0.172] | 0/16 |
| aorta | 0.159 [0.119–0.200] | 15/16 |
| traqueia | -0.089 [-0.208–0.031] | 5/16 |
| coluna | -0.007 [-0.037–0.023] | 6/16 |
| esterno | -0.083 [-0.157–-0.015] | 6/16 |
| costelas E | 0.020 [0.004–0.035] | 13/16 |
| costelas D | 0.033 [0.020–0.047] | 15/16 |

#### Pareado template_ef − hull (ideal (oráculo)), HD95 (mm; negativo = template melhor), só presentes

| estrutura | ΔHD95 médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull (pior) |
|---|---|---|
| pulmão D | -2.728 [-4.984–-0.368] | 4/16 |
| pulmão E | -3.357 [-6.215–-0.115] | 3/16 |
| coração | -7.624 [-8.564–-6.559] | 0/16 |
| aorta | -11.442 [-13.647–-9.106] | 0/16 |
| traqueia | 2.649 [-0.184–5.802] | 11/16 |
| coluna | -5.101 [-6.125–-4.188] | 0/16 |
| esterno | -0.598 [-2.302–1.221] | 6/16 |
| costelas E | -24.990 [-28.590–-20.712] | 1/16 |
| costelas D | -28.371 [-31.826–-24.897] | 0/16 |

### Condição: ideal realista

| estrutura | método | n/N | Dice | IoU | Dice só forma | HD95 (mm) | MSD (mm) | erro vol. abs. (%) | erro vol. mediano (%) |
|---|---|---|---|---|---|---|---|---|---|
| pulmão D | hull | 16/16 | 0.78 [0.77–0.80] | 0.65 [0.63–0.66] | 0.78 [0.77–0.79] | 27.0 [25.4–29.0] | 9.5 [9.1–10.0] | 41 [38–44] | +41 |
| pulmão D | template | 16/16 | 0.81 [0.79–0.83] | 0.69 [0.66–0.71] | 0.82 [0.80–0.84] | 22.5 [20.1–25.1] | 7.2 [6.5–7.8] | 5 [3–8] | -2 |
| pulmão D | template_ef | 16/16 | 0.81 [0.79–0.83] | 0.69 [0.66–0.71] | 0.82 [0.80–0.84] | 22.5 [20.1–25.1] | 7.2 [6.5–7.8] | 5 [3–8] | -2 |
| pulmão E | hull | 16/16 | 0.78 [0.77–0.79] | 0.64 [0.62–0.65] | 0.78 [0.76–0.79] | 24.8 [23.0–26.5] | 8.6 [8.2–9.0] | 36 [33–40] | +34 |
| pulmão E | template | 16/16 | 0.79 [0.77–0.81] | 0.66 [0.63–0.69] | 0.80 [0.79–0.82] | 22.1 [19.1–25.4] | 6.8 [6.2–7.5] | 9 [6–11] | -7 |
| pulmão E | template_ef | 16/16 | 0.79 [0.77–0.81] | 0.66 [0.63–0.69] | 0.80 [0.79–0.82] | 22.1 [19.1–25.4] | 6.8 [6.2–7.5] | 9 [6–11] | -7 |
| coração | hull | 16/16 | 0.67 [0.66–0.69] | 0.51 [0.49–0.52] | 0.73 [0.72–0.74] | 24.1 [23.2–25.0] | 8.3 [7.9–8.8] | 38 [36–41] | +39 |
| coração | template | 16/16 | 0.50 [0.48–0.52] | 0.34 [0.32–0.35] | 0.54 [0.53–0.55] | 16.4 [15.5–17.3] | 5.4 [5.1–5.7] | 33 [32–35] | -34 |
| coração | template_ef | 16/16 | 0.50 [0.48–0.52] | 0.34 [0.32–0.35] | 0.54 [0.53–0.55] | 16.4 [15.5–17.3] | 5.4 [5.1–5.7] | 33 [32–35] | -34 |
| aorta | hull | 16/16 | 0.48 [0.46–0.50] | 0.32 [0.30–0.34] | 0.47 [0.45–0.50] | 26.9 [24.5–30.0] | 7.9 [7.2–8.7] | 104 [96–113] | +103 |
| aorta | template | 16/16 | 0.65 [0.61–0.69] | 0.49 [0.45–0.54] | 0.75 [0.73–0.76] | 15.6 [13.5–18.0] | 4.8 [4.2–5.5] | 9 [6–13] | +8 |
| aorta | template_ef | 16/16 | 0.65 [0.61–0.69] | 0.49 [0.45–0.54] | 0.75 [0.73–0.76] | 15.6 [13.5–18.0] | 4.8 [4.2–5.5] | 9 [6–13] | +8 |
| traqueia | hull | 16/16 | 0.46 [0.39–0.53] | 0.31 [0.25–0.37] | 0.79 [0.76–0.81] | 11.2 [9.9–12.3] | 4.6 [4.0–5.1] | 7 [4–10] | +4 |
| traqueia | template | 16/16 | 0.46 [0.40–0.52] | 0.31 [0.26–0.36] | 0.71 [0.67–0.75] | 12.1 [9.5–15.4] | 4.5 [3.8–5.2] | 11 [8–15] | +8 |
| traqueia | template_ef | 16/16 | 0.46 [0.40–0.52] | 0.31 [0.26–0.36] | 0.71 [0.67–0.75] | 12.1 [9.5–15.4] | 4.5 [3.8–5.2] | 11 [8–15] | +8 |
| coluna | hull | 16/16 | 0.51 [0.50–0.52] | 0.34 [0.33–0.35] | 0.52 [0.51–0.53] | 16.2 [15.6–16.8] | 6.6 [6.3–6.8] | 109 [106–111] | +107 |
| coluna | template | 16/16 | 0.52 [0.49–0.55] | 0.35 [0.33–0.38] | 0.59 [0.57–0.60] | 10.5 [9.5–11.6] | 3.5 [3.2–3.8] | 4 [3–5] | -2 |
| coluna | template_ef | 16/16 | 0.52 [0.49–0.55] | 0.35 [0.33–0.38] | 0.59 [0.57–0.60] | 10.5 [9.5–11.6] | 3.5 [3.2–3.8] | 4 [3–5] | -2 |
| esterno | hull | 16/16 | 0.65 [0.63–0.68] | 0.49 [0.46–0.52] | 0.83 [0.82–0.84] | 10.7 [9.5–11.8] | 3.3 [3.0–3.5] | 5 [3–7] | +4 |
| esterno | template | 16/16 | 0.61 [0.54–0.67] | 0.45 [0.38–0.51] | 0.82 [0.81–0.83] | 8.5 [7.4–9.6] | 3.4 [3.0–4.0] | 7 [5–9] | +5 |
| esterno | template_ef | 16/16 | 0.61 [0.54–0.67] | 0.45 [0.38–0.51] | 0.82 [0.81–0.83] | 8.5 [7.4–9.6] | 3.4 [3.0–4.0] | 7 [5–9] | +5 |
| costelas E | hull | 16/16 | 0.06 [0.05–0.06] | 0.03 [0.03–0.03] | 0.07 [0.06–0.08] | 71.2 [67.6–75.0] | 27.1 [25.6–28.8] | 491 [444–545] | +458 |
| costelas E | template | 16/16 | 0.09 [0.07–0.10] | 0.05 [0.04–0.05] | 0.08 [0.07–0.09] | 41.8 [35.8–47.9] | 12.2 [10.8–13.6] | 129 [103–155] | +121 |
| costelas E | template_ef | 16/16 | 0.09 [0.07–0.10] | 0.05 [0.04–0.05] | 0.08 [0.07–0.09] | 41.8 [35.8–47.9] | 12.2 [10.8–13.6] | 129 [103–155] | +121 |
| costelas D | hull | 16/16 | 0.06 [0.05–0.07] | 0.03 [0.03–0.03] | 0.07 [0.07–0.08] | 71.1 [66.9–75.2] | 26.7 [25.3–28.1] | 484 [438–530] | +478 |
| costelas D | template | 16/16 | 0.10 [0.08–0.12] | 0.05 [0.04–0.06] | 0.08 [0.07–0.09] | 38.1 [34.2–42.4] | 11.2 [10.2–12.2] | 124 [97–153] | +104 |
| costelas D | template_ef | 16/16 | 0.10 [0.08–0.12] | 0.05 [0.04–0.06] | 0.08 [0.07–0.09] | 38.1 [34.2–42.4] | 11.2 [10.2–12.2] | 124 [97–153] | +104 |

#### Pareado template_ef − hull (ideal realista), Dice, ausente = 0

| estrutura | Δdice médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull |
|---|---|---|
| pulmão D | 0.027 [0.011–0.044] | 11/16 |
| pulmão E | 0.016 [-0.005–0.033] | 12/16 |
| coração | -0.170 [-0.202–-0.139] | 0/16 |
| aorta | 0.169 [0.126–0.214] | 15/16 |
| traqueia | -0.000 [-0.123–0.123] | 6/16 |
| coluna | 0.011 [-0.021–0.044] | 8/16 |
| esterno | -0.046 [-0.121–0.025] | 8/16 |
| costelas E | 0.029 [0.018–0.039] | 15/16 |
| costelas D | 0.040 [0.024–0.056] | 14/16 |

#### Pareado template_ef − hull (ideal realista), HD95 (mm; negativo = template melhor), só presentes

| estrutura | ΔHD95 médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull (pior) |
|---|---|---|
| pulmão D | -4.462 [-6.764–-2.161] | 3/16 |
| pulmão E | -2.704 [-5.467–0.270] | 3/16 |
| coração | -7.745 [-8.668–-6.725] | 0/16 |
| aorta | -11.296 [-13.489–-9.022] | 0/16 |
| traqueia | 0.956 [-2.024–4.327] | 8/16 |
| coluna | -5.663 [-6.757–-4.614] | 0/16 |
| esterno | -2.248 [-4.084–-0.334] | 4/16 |
| costelas E | -29.449 [-34.064–-24.132] | 1/16 |
| costelas D | -32.945 [-36.594–-28.847] | 0/16 |

### Condição: PA real + perfil ideal

| estrutura | método | n/N | Dice | IoU | Dice só forma | HD95 (mm) | MSD (mm) | erro vol. abs. (%) | erro vol. mediano (%) |
|---|---|---|---|---|---|---|---|---|---|
| pulmão D | hull | 16/16 | 0.83 [0.81–0.84] | 0.71 [0.68–0.73] | 0.84 [0.81–0.85] | 29.1 [26.9–31.2] | 7.9 [7.2–8.6] | 7 [5–10] | +1 |
| pulmão D | template | 16/16 | 0.78 [0.75–0.80] | 0.64 [0.61–0.67] | 0.78 [0.76–0.80] | 22.8 [21.0–24.5] | 8.2 [7.5–9.0] | 23 [20–26] | -22 |
| pulmão D | template_ef | 16/16 | 0.78 [0.75–0.80] | 0.64 [0.61–0.67] | 0.78 [0.76–0.80] | 22.8 [21.0–24.5] | 8.2 [7.5–9.0] | 23 [20–26] | -22 |
| pulmão E | hull | 16/16 | 0.82 [0.80–0.84] | 0.70 [0.67–0.73] | 0.83 [0.82–0.85] | 24.2 [22.0–26.6] | 7.1 [6.5–7.8] | 12 [6–18] | +8 |
| pulmão E | template | 16/16 | 0.75 [0.73–0.78] | 0.61 [0.57–0.64] | 0.77 [0.76–0.79] | 23.8 [21.1–26.9] | 8.2 [7.5–9.0] | 20 [16–25] | -23 |
| pulmão E | template_ef | 16/16 | 0.75 [0.73–0.78] | 0.61 [0.57–0.64] | 0.77 [0.76–0.79] | 23.8 [21.1–26.9] | 8.2 [7.5–9.0] | 20 [16–25] | -23 |
| coração | hull | 16/16 | 0.69 [0.65–0.71] | 0.53 [0.49–0.56] | 0.73 [0.70–0.76] | 31.3 [29.2–33.7] | 8.9 [8.2–9.6] | 19 [12–27] | -5 |
| coração | template | 16/16 | 0.43 [0.40–0.46] | 0.28 [0.25–0.30] | 0.49 [0.46–0.51] | 24.6 [22.4–27.0] | 7.6 [7.0–8.3] | 43 [39–48] | -42 |
| coração | template_ef | 16/16 | 0.43 [0.40–0.46] | 0.28 [0.25–0.30] | 0.49 [0.46–0.51] | 24.6 [22.4–27.0] | 7.6 [7.0–8.3] | 43 [39–48] | -42 |
| aorta | hull | 16/16 | 0.24 [0.19–0.28] | 0.14 [0.11–0.16] | 0.14 [0.10–0.18] | 152.4 [126.6–172.0] | 40.0 [32.6–47.1] | 76 [63–94] | -65 |
| aorta | template | 16/16 | 0.37 [0.30–0.42] | 0.23 [0.19–0.27] | 0.28 [0.22–0.34] | 36.9 [21.8–54.5] | 10.6 [6.9–15.2] | 54 [46–61] | -51 |
| aorta | template_ef | 16/16 | 0.37 [0.30–0.42] | 0.23 [0.19–0.27] | 0.28 [0.22–0.34] | 36.9 [21.8–54.5] | 10.6 [6.9–15.2] | 54 [46–61] | -51 |
| traqueia | hull | 16/16 | 0.52 [0.45–0.59] | 0.37 [0.30–0.43] | 0.64 [0.56–0.72] | 25.6 [17.6–37.0] | 7.1 [4.4–11.3] | 41 [19–71] | -20 |
| traqueia | template | 16/16 | 0.33 [0.28–0.38] | 0.20 [0.17–0.24] | 0.61 [0.56–0.66] | 23.5 [20.3–26.9] | 7.6 [6.2–9.8] | 22 [15–31] | -14 |
| traqueia | template_ef | 16/16 | 0.33 [0.28–0.38] | 0.20 [0.17–0.24] | 0.61 [0.56–0.66] | 23.5 [20.3–26.9] | 7.6 [6.2–9.8] | 22 [15–31] | -14 |
| coluna | hull | 16/16 | 0.55 [0.50–0.59] | 0.38 [0.34–0.42] | 0.57 [0.51–0.62] | 34.8 [17.0–59.1] | 9.7 [5.4–15.6] | 26 [18–34] | +20 |
| coluna | template | 16/16 | 0.46 [0.44–0.48] | 0.30 [0.28–0.32] | 0.51 [0.49–0.54] | 18.3 [16.7–19.9] | 4.8 [4.3–5.3] | 41 [38–46] | -42 |
| coluna | template_ef | 16/16 | 0.46 [0.44–0.48] | 0.30 [0.28–0.32] | 0.51 [0.49–0.54] | 18.3 [16.7–19.9] | 4.8 [4.3–5.3] | 41 [38–46] | -42 |
| esterno | hull | 16/16 | 0.29 [0.20–0.37] | 0.18 [0.12–0.24] | 0.67 [0.65–0.69] | 17.8 [14.9–20.9] | 7.7 [5.9–10.1] | 24 [18–30] | -23 |
| esterno | template | 16/16 | 0.38 [0.27–0.48] | 0.25 [0.18–0.33] | 0.68 [0.66–0.70] | 18.1 [13.9–23.6] | 7.8 [5.0–11.7] | 27 [21–34] | -30 |
| esterno | template_ef | 16/16 | 0.38 [0.27–0.48] | 0.25 [0.18–0.33] | 0.68 [0.66–0.70] | 18.1 [13.9–23.6] | 7.8 [5.0–11.7] | 27 [21–34] | -30 |
| costelas E | hull | 0/16 | — | — | — | — | — | — | — |
| costelas E | template | 0/16 | — | — | — | — | — | — | — |
| costelas E | template_ef | 0/16 | — | — | — | — | — | — | — |
| costelas D | hull | 0/16 | — | — | — | — | — | — | — |
| costelas D | template | 0/16 | — | — | — | — | — | — | — |
| costelas D | template_ef | 0/16 | — | — | — | — | — | — | — |

#### Pareado template_ef − hull (PA real + perfil ideal), Dice, ausente = 0

| estrutura | Δdice médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull |
|---|---|---|
| pulmão D | -0.049 [-0.063–-0.037] | 0/16 |
| pulmão E | -0.071 [-0.086–-0.058] | 0/16 |
| coração | -0.254 [-0.278–-0.227] | 0/16 |
| aorta | 0.132 [0.071–0.184] | 14/16 |
| traqueia | -0.193 [-0.253–-0.123] | 3/16 |
| coluna | -0.090 [-0.127–-0.047] | 2/16 |
| esterno | 0.092 [0.024–0.161] | 11/16 |
| costelas E | 0.000 [0.000–0.000] | 0/16 |
| costelas D | 0.000 [0.000–0.000] | 0/16 |

#### Pareado template_ef − hull (PA real + perfil ideal), HD95 (mm; negativo = template melhor), só presentes

| estrutura | ΔHD95 médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull (pior) |
|---|---|---|
| pulmão D | -6.288 [-8.146–-4.398] | 1/16 |
| pulmão E | -0.378 [-2.228–1.514] | 6/16 |
| coração | -6.689 [-9.732–-3.965] | 2/16 |
| aorta | -115.478 [-144.548–-77.167] | 2/16 |
| traqueia | -2.077 [-13.080–5.850] | 9/16 |
| coluna | -16.522 [-40.401–0.318] | 8/16 |
| esterno | 0.224 [-2.666–3.883] | 7/16 |
| costelas E | — | 0/0 |
| costelas D | — | 0/0 |

### Condição: pipeline real

| estrutura | método | n/N | Dice | IoU | Dice só forma | HD95 (mm) | MSD (mm) | erro vol. abs. (%) | erro vol. mediano (%) |
|---|---|---|---|---|---|---|---|---|---|
| pulmão D | hull | 11/16 | 0.73 [0.67–0.79] | 0.59 [0.51–0.65] | 0.74 [0.67–0.80] | 39.7 [32.1–48.1] | 12.2 [9.7–15.0] | 20 [10–32] | -5 |
| pulmão D | template | 11/16 | 0.68 [0.60–0.75] | 0.53 [0.44–0.60] | 0.68 [0.60–0.75] | 34.1 [26.8–42.0] | 12.1 [9.8–14.7] | 36 [26–47] | -27 |
| pulmão D | template_ef | 11/16 | 0.68 [0.60–0.75] | 0.53 [0.44–0.60] | 0.68 [0.60–0.75] | 34.1 [26.8–42.0] | 12.1 [9.8–14.7] | 36 [26–47] | -27 |
| pulmão E | hull | 11/16 | 0.70 [0.61–0.77] | 0.55 [0.46–0.62] | 0.72 [0.65–0.78] | 37.8 [32.4–44.2] | 12.1 [9.6–14.7] | 20 [14–28] | +7 |
| pulmão E | template | 11/16 | 0.65 [0.57–0.72] | 0.50 [0.42–0.57] | 0.67 [0.60–0.74] | 33.7 [26.7–41.2] | 11.6 [9.4–14.1] | 36 [25–46] | -37 |
| pulmão E | template_ef | 11/16 | 0.65 [0.57–0.72] | 0.50 [0.42–0.57] | 0.67 [0.60–0.74] | 33.7 [26.7–41.2] | 11.6 [9.4–14.1] | 36 [25–46] | -37 |
| coração | hull | 7/16 | 0.18 [0.05–0.30] | 0.11 [0.03–0.19] | 0.36 [0.22–0.51] | 119.5 [63.6–181.2] | 74.4 [27.4–129.2] | 68 [53–82] | -68 |
| coração | template | 11/16 | 0.15 [0.07–0.23] | 0.09 [0.04–0.14] | 0.31 [0.24–0.37] | 88.9 [57.9–124.6] | 46.1 [21.2–76.7] | 58 [42–74] | -70 |
| coração | template_ef | 11/16 | 0.15 [0.07–0.23] | 0.09 [0.04–0.14] | 0.31 [0.24–0.37] | 88.9 [57.9–124.6] | 46.1 [21.2–76.7] | 58 [42–74] | -70 |
| aorta | hull | 9/16 | 0.05 [0.02–0.09] | 0.03 [0.01–0.05] | 0.00 [0.00–0.00] | 175.1 [157.4–195.4] | 72.9 [54.8–95.0] | 92 [87–96] | -93 |
| aorta | template | 9/16 | 0.05 [0.02–0.08] | 0.03 [0.01–0.04] | 0.03 [0.01–0.05] | 166.4 [143.3–195.0] | 67.8 [44.7–97.8] | 92 [89–95] | -93 |
| aorta | template_ef | 9/16 | 0.05 [0.02–0.08] | 0.03 [0.01–0.04] | 0.03 [0.01–0.05] | 166.4 [143.3–195.0] | 67.8 [44.7–97.8] | 92 [89–95] | -93 |
| traqueia | hull | 7/16 | 0.04 [0.01–0.10] | 0.02 [0.00–0.05] | 0.22 [0.11–0.33] | 103.3 [61.3–152.2] | 70.9 [27.9–122.8] | 58 [34–82] | -58 |
| traqueia | template | 11/16 | 0.12 [0.03–0.22] | 0.07 [0.02–0.13] | 0.35 [0.27–0.43] | 77.4 [45.0–115.0] | 50.7 [21.6–87.2] | 70 [32–132] | -29 |
| traqueia | template_ef | 11/16 | 0.12 [0.03–0.22] | 0.07 [0.02–0.13] | 0.35 [0.27–0.43] | 77.4 [45.0–115.0] | 50.7 [21.6–87.2] | 70 [32–132] | -29 |
| coluna | hull | 8/16 | 0.09 [0.03–0.15] | 0.05 [0.02–0.09] | 0.23 [0.14–0.33] | 154.3 [113.5–194.9] | 56.6 [39.7–73.6] | 76 [62–87] | -78 |
| coluna | template | 9/16 | 0.20 [0.10–0.29] | 0.12 [0.06–0.18] | 0.28 [0.19–0.37] | 71.0 [41.6–109.6] | 30.8 [11.2–61.2] | 66 [46–83] | -73 |
| coluna | template_ef | 9/16 | 0.20 [0.10–0.29] | 0.12 [0.06–0.18] | 0.28 [0.19–0.37] | 71.0 [41.6–109.6] | 30.8 [11.2–61.2] | 66 [46–83] | -73 |
| esterno | hull | 9/16 | 0.04 [0.00–0.08] | 0.02 [0.00–0.05] | 0.22 [0.14–0.28] | 136.3 [87.9–186.5] | 83.3 [47.5–119.9] | 109 [55–166] | +2 |
| esterno | template | 9/16 | 0.03 [0.00–0.09] | 0.02 [0.00–0.05] | 0.18 [0.11–0.25] | 123.6 [77.8–171.0] | 82.7 [44.5–123.0] | 256 [99–445] | +54 |
| esterno | template_ef | 9/16 | 0.03 [0.00–0.09] | 0.02 [0.00–0.05] | 0.18 [0.11–0.25] | 123.6 [77.8–171.0] | 82.7 [44.5–123.0] | 256 [99–445] | +54 |
| costelas E | hull | 0/16 | — | — | — | — | — | — | — |
| costelas E | template | 0/16 | — | — | — | — | — | — | — |
| costelas E | template_ef | 0/16 | — | — | — | — | — | — | — |
| costelas D | hull | 0/16 | — | — | — | — | — | — | — |
| costelas D | template | 0/16 | — | — | — | — | — | — | — |
| costelas D | template_ef | 0/16 | — | — | — | — | — | — | — |

#### Pareado template_ef − hull (pipeline real), Dice, ausente = 0

| estrutura | Δdice médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull |
|---|---|---|
| pulmão D | -0.037 [-0.056–-0.020] | 0/16 |
| pulmão E | -0.032 [-0.049–-0.016] | 0/16 |
| coração | 0.027 [-0.025–0.086] | 5/16 |
| aorta | -0.002 [-0.012–0.010] | 3/16 |
| traqueia | 0.061 [-0.006–0.141] | 4/16 |
| coluna | 0.069 [0.020–0.132] | 8/16 |
| esterno | -0.004 [-0.018–0.007] | 1/16 |
| costelas E | 0.000 [0.000–0.000] | 0/16 |
| costelas D | 0.000 [0.000–0.000] | 0/16 |

#### Pareado template_ef − hull (pipeline real), HD95 (mm; negativo = template melhor), só presentes

| estrutura | ΔHD95 médio (template_ef − hull) [IC 95%] | casos em que template_ef > hull (pior) |
|---|---|---|
| pulmão D | -5.596 [-7.587–-3.389] | 1/11 |
| pulmão E | -4.117 [-6.254–-2.125] | 2/11 |
| coração | -24.269 [-36.778–-11.700] | 1/7 |
| aorta | -8.656 [-15.941–0.570] | 2/9 |
| traqueia | -16.611 [-29.997–-3.472] | 1/7 |
| coluna | -100.452 [-152.248–-50.448] | 0/8 |
| esterno | -3.500 [-14.911–7.425] | 4/8 |
| costelas E | — | 0/0 |
| costelas D | — | 0/0 |

### Qualidade 2D do pipeline real contra a projeção ideal (Dice 2D por incidência)

| incidência | estrutura | Dice 2D médio [IC 95%] | presente |
|---|---|---|---|
| PA | pulmão D | 0.84 [0.82–0.86] | 16/16 |
| PA | pulmão E | 0.88 [0.86–0.89] | 16/16 |
| PA | coração | 0.80 [0.76–0.83] | 16/16 |
| PA | aorta | 0.18 [0.12–0.24] | 14/16 |
| PA | traqueia | 0.62 [0.48–0.74] | 15/16 |
| PA | coluna | 0.68 [0.60–0.75] | 16/16 |
| PA | esterno | 0.00 [0.00–0.00] | 0/16 |
| LAT | pulmões (campo) | 0.46 [0.28–0.64] | 11/16 |
| LAT | coração | 0.14 [0.06–0.23] | 9/16 |
| LAT | aorta | 0.00 [0.00–0.00] | 0/16 |
| LAT | traqueia | 0.03 [0.00–0.07] | 3/16 |
| LAT | coluna | 0.19 [0.10–0.30] | 11/16 |
| LAT | esterno | 0.05 [0.01–0.11] | 6/16 |
