# Trilha R6 — lotes B0 (cache IU completo) e B (alertas e regras do tórax frontal)

Data: 2026-12-16. Branch `claude/ecg-rx-ai-reader-nd20rs` (sem commit; o orquestrador mescla). ECG fora de escopo.
Ferramenta de apoio/ensino, não dispositivo médico. Nenhum número abaixo foi estimado de cabeça: cada um sai de um
comando listado na seção "Comandos" e tem N e IC95% (Wilson para proporções; bootstrap por estudo para AUC/ECE).

**Disciplina de dados.** IU X-ray é **só dev** (o TorchXRayVision 'all' treinou em OpenI = IU → otimista). Não existe
"teste IU": todo número IU é **"IU dev, validação cruzada por estudo"** (5 folds, `sha1(estudo) % 5`; cortes ajustados
em 4 folds, aplicados no 5º, resultados empilhados). Negativos = estudos `rx.normal` (a calibração/espec. é "vs
rx.normal"); a amostra é enriquecida, então probabilidades calibradas valem para esta mistura, não para a prevalência
de um serviço. Europe PMC (legendas = rótulo fraco) entra só como **externo fraco, descritivo, 1 execução**, na parte
"teste" do split proposto (`patient_hash` por PMCID, 70% dev) — o registro em `splits.json` é do orquestrador
(patch `docs/planning/patches/B_splits_europepmc.patch`); até lá as linhas carregam `split_pending=true`.

## B0 — Cache IU completo

`backend/bench/rx_round2.py` reescrito (ver Arquivos). Amostra fixa (semente 0): todos os estudos com rótulo-alvo +
600 `rx.normal` + 300 outros anormais = **1.759 estudos / 3.415 imagens** (bate com a contagem do plano). Contagens por
rótulo (estudos): normal 600, opacidade 376, cardiomegalia 364, atelectasia 315, consolidação 153, derrame 149, seio
costofrênico 73, hemicúpula 115, congestão 92, nódulo 51, fratura 40, pneumotórax 26, hérnia hiatal 21.

**Estado: incompleto.** `analyze_image` sem tag com modelos custa ~10 s/imagem só no PSPNet (perfil: 9,6 de 10,4 s
num núcleo) e a máquina estava com carga 15–21 em 4 núcleos (outros processos); com 2 workers rendeu 3–10
imagens/min. No fechamento deste log: **421/3.415 imagens em cache, 0 erros (100% `ok` entre as processadas; aceite
"≥ 95% ok" a reconfirmar no fim)**. A extração continua em segundo plano, retomável
(`cd backend && python -m bench.rx_round2 extract --source iu --workers 2`; `counts` mostra o andamento). Ordem por
camadas: frontais de normais/derrame/cardiomegalia → frontais de outros alvos → demais frontais → laterais.
Mitigação: o B1 usou o **passe rápido só-DenseNet** sobre as 1.890 imagens não laterais (completo); B2/B3/B4 rodaram
nos **estudos completos** do cache (todas as imagens não laterais processadas), N indicado em cada tabela.
Achado lateral: 48 imagens frontais pelo manifesto foram classificadas LATERAL pela nossa vista sem tag e 16 caíram
fora de escopo → 17% dos estudos completos ficaram "sem predição" (lotes C/D).


## B1 — Recalibração dos alertas do modelo (DenseNet TXRV 'all'), com graduação "possível / sugestivo"

**Dados.** Tabela de escores completa do B0: passe rápido só-DenseNet (`python -m bench.rx_round2 scores --source iu`,
mesmo pré-processamento de `analyze_image`: u8, limpeza de texto queimado, polaridade sem a arbitragem do PSPNet,
autocrop, `to_work`) sobre as **1.890 imagens não laterais (manifesto)** dos 1.759 estudos da amostra B0 → **1.677
estudos com escore**, 570 `rx.normal`. Agregação por estudo = máximo das frontais. Conferido contra o cache completo:
as linhas do cache completo recomputadas com o código de produção reproduzem os achados gravados (121/121; 6 diferem
só pelo agrupamento de opacidade introduzido depois — ver abaixo).

**Desenho (mantido do R2, só os pontos mudam):** isotônica (PAV) por patologia + zonas. Novo no R6: zona
**`possivel`** entre `indeterminado` e `sugestivo`:

| Zona | Corte (escore cru; equivalente na probabilidade calibrada, curva monótona) | Saída |
|---|---|---|
| não sugerido | < corte de sens. 95% nos positivos | nada (nunca "afastado") |
| indeterminado | ≥ sens. 95% e < corte "possível" | "Indeterminado para X (≈ p%)" — não é alerta |
| **possível** (novo) | ≥ **espec. 0,85 vs rx.normal** e < "sugestivo" | "Possível X (probabilidade calibrada ≈ p%)", confiança ≤ 0,45 |
| sugestivo | ≥ espec. 0,90 vs rx.normal | "Sugestivo de X (probabilidade calibrada ≈ p%)" |

No laudo determinístico as duas zonas de alerta saem como "Modelo auxiliar: possível X (…)" (teto do nível
SUGERIDO_MODELO no léxico); na barreira `claim_check` as duas sustentam a menção (antes só "sugestivo").
Arquivo sem `raw_possible` → comportamento antigo de 3 zonas.

**Resultados (IU dev, validação cruzada por estudo; "antes" = arquivo enviado até hoje aplicado aos mesmos estudos —
parte desses estudos estava no cache de 800 que o ajustou, logo o "antes" é levemente otimista):**

| Patologia | N (pos/neg normais) | AUC [IC95] | ECE cal. CV [IC95] | possível+ sens / espec (CV) | sugestivo sens / espec (CV) | pos. em 'não sugerido' (CV) | antes: sugestivo sens / espec | antes: pos. 'não sugerido' |
|---|---|---|---|---|---|---|---|---|
| Atelectasis | 306/570 | 0.878 [0.857–0.898] | 0.026 [0.022–0.057] | 0.725 [0.673–0.772] / 0.849 [0.817–0.876] | 0.624 [0.569–0.677] / 0.905 [0.878–0.927] | 0.046 [0.027–0.075] | 0.559 [0.503–0.613] / 0.923 [0.898–0.942] | 0.075 [0.051–0.110] |
| Consolidation | 149/570 | 0.895 [0.868–0.920] | 0.041 [0.028–0.067] | 0.792 [0.720–0.849] / 0.849 [0.817–0.876] | 0.678 [0.599–0.748] / 0.902 [0.875–0.924] | 0.060 [0.032–0.111] | 0.631 [0.551–0.704] / 0.909 [0.882–0.930] | 0.060 [0.032–0.111] |
| Pneumonia | 149/570 | 0.819 [0.784–0.853] | 0.033 [0.024–0.067] | 0.591 [0.510–0.666] / 0.849 [0.817–0.876] | 0.436 [0.359–0.516] / 0.898 [0.871–0.920] | 0.060 [0.032–0.111] | 0.510 [0.431–0.589] / 0.879 [0.850–0.903] | 0.107 [0.067–0.167] |
| Effusion | 181/570 | 0.930 [0.906–0.951] | 0.041 [0.028–0.064] | 0.884 [0.829–0.923] / 0.847 [0.816–0.875] | 0.829 [0.767–0.877] / 0.900 [0.873–0.922] | 0.050 [0.026–0.092] | 0.823 [0.761–0.872] / 0.911 [0.884–0.931] | 0.094 [0.059–0.145] |
| Cardiomegaly | 344/570 | 0.927 [0.912–0.941] | 0.033 [0.024–0.059] | 0.826 [0.782–0.862] / 0.849 [0.817–0.876] | 0.721 [0.671–0.766] / 0.904 [0.876–0.925] | 0.055 [0.036–0.085] | 0.666 [0.614–0.713] / 0.923 [0.898–0.942] | 0.044 [0.027–0.071] |
| Pneumothorax | 26/570 | 0.867 [0.802–0.926] | 0.019 [0.010–0.036] | 0.692 [0.500–0.835] / 0.879 [0.850–0.903] | 0.538 [0.355–0.712] / 0.905 [0.878–0.927] | 0.077 [0.021–0.241] | sem curva | — |

Leitura: com N 6–14× maior, as metas do plano em CV são atingidas — ECE ≤ 0,05 com limite superior ≤ 0,07 nos 5
alvos enviados; sens. "sugestivo" a espec. 0,90: derrame 0,83 e cardiomegalia 0,72 (meta ≥ 0,70), consolidação 0,68 e
atelectasia 0,62 (meta ≥ 0,55); positivos em "não sugerido" 4,6–6,0% (meta ≤ 5%: no limite; derrame caiu de 9,4% para
5,0%). Pneumonia (mesmo rótulo de consolidação) é o elo fraco (sens. sugestivo 0,44).

**Enviado:** curvas de Atelectasis, Consolidation, Pneumonia, Effusion, Cardiomegaly (`bench/tuning/rx_calibration.json`
versão 2, com `raw_possible`/`p_possible`) e os limiares de fallback correspondentes (`rx_thresholds.json`).

**Avaliado e NÃO enviado:**
- **Pneumotórax** (26 positivos ≥ 20, plano B1-i): curva cabe (AUC 0,867 [0,802–0,926]), mas os cortes ficam no platô
  0,50 do TXRV (0,501/0,502) e, no externo fraco, passou a disparar em 47–52% das figuras Europe PMC **sem** a legenda
  (antes 0,3%). Continua "sem curva, nunca afastado" (`INSUFFICIENT_EVIDENCE`, limiar cru 0,65).
- **Rótulos aproximados** (Lung Opacity, Infiltration, Edema←congestão, Enlarged Cardiomediastinum←cardiomegalia,
  Emphysema←hiperinsuflação, Nodule, Fracture, Hernia): AUC 0,78–0,97 em CV (ver `calib_all` em Comandos), mas cada
  curva extra a espec. 0,90 soma alarmes em normais: com as 14 patologias, `rx.normal` sem nenhum alerta do modelo cai
  para 0,612 [0,572–0,651] (sugestivo) / 0,535 [0,494–0,576] (possível). Ficam no comportamento antigo (cru ≥ 0,65).
- **Ensemble por dataset do TXRV (B1-ii): não feito** (exige rerodar as 1.890 imagens com 7 pesos; máquina
  compartilhada e lenta nesta sessão).

**Agrupamento de opacidade (B1-iii, feito em `findings.py`):** Consolidation/Pneumonia/Lung Opacity/Infiltration
viram **um** achado exibido (o de zona mais alta; os demais entram como evidência). Códigos inalterados.

**Orçamento de alertas (decisão do dono).** Metas por patologia e meta "normais sem alerta ≥ 0,75" brigam entre si:
cada patologia a espec. 0,90 erra em ~10% dos normais e os erros se somam. Só alertas do modelo, 5 patologias
enviadas, CV:

| espec. por patologia | rx.normal sem alerta do modelo (5 patologias, CV) | Atelectasis | Consolidation | Pneumonia | Effusion | Cardiomegaly |
|---|---|---|---|---|---|---|
| 0.85 | 0.663 [0.623–0.701] (378/570) | 0.73 | 0.79 | 0.59 | 0.88 | 0.83 |
| 0.90 | 0.735 [0.697–0.770] (419/570) | 0.62 | 0.68 | 0.44 | 0.83 | 0.72 |
| 0.92 | 0.775 [0.739–0.808] (442/570) | 0.57 | 0.60 | 0.34 | 0.80 | 0.68 |
| 0.93 | 0.802 [0.767–0.832] (457/570) | 0.53 | 0.54 | 0.30 | 0.77 | 0.65 |
| 0.95 | 0.842 [0.810–0.870] (480/570) | 0.44 | 0.47 | 0.25 | 0.73 | 0.60 |
| 0.97 | 0.900 [0.873–0.922] (513/570) | 0.32 | 0.34 | 0.15 | 0.66 | 0.50 |

Com o desenho enviado (possível a 0,85 + sugestivo a 0,90): 0,663 dos normais sem nenhum alerta do modelo se
"possível" contar como alerta; 0,735 se só "sugestivo" contar (definição do plano). Para ≥ 0,75 só com "sugestivo" é
preciso espec. ≈ 0,92 por patologia (sens. derrame 0,80, cardiomegalia 0,68, consolidação 0,60).

## B2 — Derrame/seio costofrênico por geometria (portão)

Features por pulmão a partir das máscaras PSPNet do cache (384 px), lado mais anormal, máximo/mínimo entre frontais;
direção fixada a priori. Combinação: logística com ≤ 3 features **escolhidas dentro de cada fold** (a seleção nunca vê
o fold de teste). `python -m bench.rx_rules_eval effusion`:

```
[B2] derrame/seio vs rx.normal: n=222 pos=37 (IU dev, estudos completos com frontal nossa)
  depth: AUC=0.853 [0.780,0.920] (n=222)
  corner_fill: AUC=0.483 [0.371,0.601] (n=222)
  lat_slope: AUC=0.887 [0.814,0.942] (n=222)
  height_ratio: AUC=0.704 [0.576,0.818] (n=222)
  hull_deficit: AUC=0.262 [0.170,0.370] (n=222)
  corner_bright: AUC=0.636 [0.553,0.725] (n=222)
  regra atual (ângulo >= 95°): sens=0.027 [0.005, 0.138] (1/37) spec=0.995 [0.970, 0.999] (184/185)
  escore Effusion (DenseNet) no mesmo conjunto: AUC=0.962 [0.923,0.993]
  combinação (<=3 features escolhidas DENTRO de cada fold; contagem {'lat_slope': 5, 'depth': 5, 'hull_deficit': 4, 'height_ratio': 1}; logística, CV por estudo): AUC=0.854 [0.775,0.922] sens@espec0,90=0.595 [0.435, 0.737] (22/37) espec=0.892 [0.839, 0.929] (165/185)
  escore + geometria vs só escore (CV, bootstrap pareado por estudo): ΔAUC=+0.040 [+0.000,+0.097]
  PORTÃO: APROVADO (AUC>=0,80, sens>=0,50 a espec>=0,90 (±0,02; CV) e ΔAUC IC inferior > 0)
```

Leitura: a regra atual (ângulo ≥ 95°) praticamente não dispara (sens. 1/37); `hull_deficit` teve AUC 0,26 na direção
a priori (a concavidade normal da cúpula é *maior* que no derrame; invertida seria ~0,74). A combinação passa o portão
**no limite**: ΔAUC sobre o escore +0,040 com IC inferior +0,0004, em 37 positivos de um cache parcial, e sem a revisão
visual de 10 FN/10 FP que o plano exige. **Decisão: não adotada**; `costophrenic_demoted` mantido e o bloco
`costophrenic_rule` do `rx_thresholds.json` atualizado com o N novo. Reavaliar quando o cache completar (≈ 220
estudos com derrame/seio) e após os overlays (ids dos FN/FP saem em `--json`, fora do git).


## B3 — "Sem alertas" em exames normais, sem esconder achados

Alerta = qualquer achado exceto técnica, "indeterminado" e severidade "normal" (inclui "possível" e ICT limítrofe);
"definição do plano" = `abnormal` ou modelo "sugestivo". Estudos completos do cache, achados recalculados com o código
de produção.

Antes (calibração antiga; regras e bandas de ICT já as do R6 — ver decomposição abaixo):
```
[B3 /tmp/claude-0/-home-user-BookGenApp/d65075c3-279f-5e29-8e52-e5fc7d943314/scratchpad/b/tuning_old/default] estudos=364 sem predição=0.170 [0.135, 0.212] (62/364)
  rx.normal sem alerta (qualquer achado exceto técnica/indeterminado): 0.524 [0.453, 0.594] (98/187)
  rx.normal sem achado abnormal / rx.model.* (definição do plano): 0.850 [0.792, 0.894] (159/187)
  disparos em normais: rx.cardiothoracic_ratio_borderline 66, rx.model.atelectasis 15, rx.tracheal_deviation 12, rx.model.cardiomegaly 8, rx.model.pneumonia 6, rx.model.consolidation 5, rx.model.effusion 4, rx.hemidiaphragm_elevation_right 4, rx.hemidiaphragm_elevation_left 2, rx.cardiomegaly 1, rx.costophrenic_blunting_right 1, rx.lung_volume_asymmetry 1
  alvo derrame: silencioso=0.079 [0.027, 0.208] (3/38) coberto=0.842 [0.696, 0.926] (32/38) sem predição=19
  alvo cardiomegalia: silencioso=0.000 [0.000, 0.047] (0/78) coberto=0.987 [0.931, 0.998] (77/78) sem predição=25
  alvo consolidacao: silencioso=0.000 [0.000, 0.194] (0/16) coberto=0.688 [0.444, 0.858] (11/16) sem predição=5
  alvo atelectasia: silencioso=0.000 [0.000, 0.138] (0/24) coberto=0.792 [0.595, 0.908] (19/24) sem predição=8
  alvo pneumotorax: silencioso=0.000 [0.000, 0.562] (0/3) coberto=0.000 [0.000, 0.562] (0/3) sem predição=0
  alvo hemicupula: silencioso=0.000 [0.000, 0.354] (0/7) coberto=0.714 [0.359, 0.918] (5/7) sem predição=4
  alvo congestao: silencioso=0.000 [0.000, 0.204] (0/15) coberto=0.067 [0.012, 0.298] (1/15) sem predição=8
  outros anormais sem alerta: 0.200 [0.036, 0.624] (1/5)
```
Depois (calibração reajustada **em 4 folds e aplicada no 5º**, limiar traqueal novo, bandas de ICT aprovadas):
```
[B3 CV refit spec_possible=0.85/default] estudos=363 sem predição=0.171 [0.136, 0.213] (62/363)
  rx.normal sem alerta (qualquer achado exceto técnica/indeterminado): 0.524 [0.453, 0.594] (98/187)
  rx.normal sem achado abnormal / rx.model.* (definição do plano): 0.840 [0.780, 0.885] (157/187)
  disparos em normais: rx.cardiothoracic_ratio_borderline 66, rx.model.atelectasis 23, rx.model.cardiomegaly 16, rx.model.pneumonia 9, rx.model.effusion 9, rx.tracheal_deviation 5, rx.model.consolidation 5, rx.hemidiaphragm_elevation_right 4, rx.hemidiaphragm_elevation_left 2, rx.cardiomegaly 1, rx.lung_volume_asymmetry 1, rx.costophrenic_blunting_right 1
  alvo derrame: silencioso=0.079 [0.027, 0.208] (3/38) coberto=0.868 [0.727, 0.942] (33/38) sem predição=19
  alvo cardiomegalia: silencioso=0.000 [0.000, 0.048] (0/77) coberto=1.000 [0.952, 1.000] (77/77) sem predição=25
  alvo consolidacao: silencioso=0.000 [0.000, 0.194] (0/16) coberto=0.688 [0.444, 0.858] (11/16) sem predição=5
  alvo atelectasia: silencioso=0.000 [0.000, 0.138] (0/24) coberto=0.875 [0.690, 0.957] (21/24) sem predição=8
  alvo pneumotorax: silencioso=0.000 [0.000, 0.562] (0/3) coberto=0.000 [0.000, 0.562] (0/3) sem predição=0
  alvo hemicupula: silencioso=0.000 [0.000, 0.354] (0/7) coberto=0.714 [0.359, 0.918] (5/7) sem predição=4
  alvo congestao: silencioso=0.000 [0.000, 0.204] (0/15) coberto=0.067 [0.012, 0.298] (1/15) sem predição=8
  outros anormais sem alerta: 0.200 [0.036, 0.624] (1/5)
```

Decomposição em `rx.normal` (184 estudos com frontal nossa, mesmo recorte): sem nenhum alerta —
calibração antiga + regra de ICT do R5 (> 0,50): **0,745 [0,677–0,802]**; calibração nova (CV) + ICT do R5:
0,685 [0,614–0,748]; calibração nova + **bandas aprovadas** (limítrofe 0,45–0,55 em PA): **0,505 [0,434–0,577]**. Só
regras geométricas (sem modelo e sem ICT): 0,908 [0,857–0,942]. O maior consumidor de "normais sem alerta" passou a ser
a faixa limítrofe do ICT (66/187 = 35% dos normais IU; o ICT de modelo tem mediana 0,438 nos normais); depois os alertas do modelo
(orçamento na seção B1). Alvos "silenciosos" (nada aparece) não subiram: derrame 3/38 nos dois, os demais 0.
Meta "normais sem alerta ≥ 0,75": **não atingida**; com a definição do plano: 0,840 [0,780–0,885] (meta atingida).

**B3-(2) regras geométricas vs percentil dos normais** (`python -m bench.rx_rules_eval geom`):
```
[B3-geom] normais com frontal: 187 (limiar proposto = percentil 97,5 dos normais nos 4 folds de treino)
  costophrenic_angle_max: atual 95.0 dispara em 0.005 [0.001, 0.030] (1/187); p95=56.70 p97,5=59.00 -> disparo CV 0.021 [0.008, 0.054] (4/187)
  mediastinal_width_ratio: atual 30.0 dispara em 0.000 [0.000, 0.020] (0/187); p95=9.47 p97,5=9.73 -> disparo CV 0.027 [0.011, 0.061] (5/187)
  tracheal_deviation_abs_pct: atual 3.0 dispara em 0.064 [0.037, 0.109] (12/187); p95=3.37 p97,5=4.07 -> disparo CV 0.032 [0.015, 0.068] (6/187)
  hemidiaphragm_left_high_pct: atual 5.0 dispara em 0.011 [0.003, 0.038] (2/187); p95=2.09 p97,5=2.60 -> disparo CV 0.032 [0.015, 0.068] (6/187)
  hemidiaphragm_right_high_pct: atual 14.0 dispara em 0.021 [0.008, 0.054] (4/187); p95=10.81 p97,5=13.11 -> disparo CV 0.027 [0.011, 0.061] (5/187)
  lung_area_ratio_low: atual -0.55 dispara em 0.000 [0.000, 0.020] (0/187); p95=-0.94 p97,5=-0.93 -> disparo CV 0.037 [0.018, 0.075] (7/187)
  lung_area_ratio_high: atual 1.3 dispara em 0.005 [0.001, 0.030] (1/187); p95=1.18 p97,5=1.21 -> disparo CV 0.032 [0.015, 0.068] (6/187)
  rótulo hemicúpula elevada (n=7): regra atual sens=0.714 [0.359, 0.918] (5/7)
```
Adotado só onde o limiar atual dispara mais que o percentil 97,5: **desvio traqueal 3,0% → 4,1%** (`geometric_rules`
no `rx_thresholds.json`; disparo em normais 12/187 → 5/187). As demais já disparam ≤ 2,5% dos normais; baixar os
limiares para o p97,5 só criaria alertas sem alvo validado (o mediastino em % nunca passa de ~10% no IU: o corte de
30% não mede o que diz — pendência de medida, não de limiar). Técnica como observação (`severity="normal"`): **não
mudado** — a contagem de arcos marca "inspiração possivelmente insuficiente" em 82% (151/185) das frontais normais;
o problema é o sinal, não a severidade (pendência).


## B4 — ICT: bandas aprovadas (PA × AP), intervalo e pediatria

**Decisão do dono (2026-12-16, repassada pelo orquestrador): bandas de `docs/research/ict_faixa_cinzenta.md` passam a
ser o PADRÃO.** Implementado em `measure.assess_ctr` (fonte única usada por `findings`, `ficha`, `laudo`,
`claim_check`):

| Grupo | Esperado (sem achado) | Limítrofe → `rx.cardiothoracic_ratio_borderline` (borderline) | Aumentado → `rx.cardiomegaly` |
|---|---|---|---|
| Adulto PA (ou sem tag, PA assumida) | < 0,45 | 0,45–0,55 | > 0,55: `abnormal` com técnica adequada e bordas livres; senão `borderline` |
| Adulto AP | < 0,50 | 0,50–0,60 | > 0,60: sempre `borderline` ("AP magnifica; conferir em PA/perfil") |
| Pediatria 5–8 anos, PA declarada (PROVISÓRIO) | < 0,50 | 0,50–0,55 | > 0,55: `borderline`; evidência `requires_physician_validation` |
| Pediatria > 8 anos, PA declarada (PROVISÓRIO) | < 0,45 | 0,45–0,55 | > 0,55: `borderline` |
| Pediatria < 60 meses, ou AP, ou PA não declarada | — | — | "ICT não avaliado nesta faixa etária/incidência" (`rx.cardiothoracic_ratio_not_assessed`, severidade `normal`) |

Intervalo sempre exibido: "ICT 0,52 (0,47–0,57)", h = max(0,03; 2,05 × MAE validado 0,025) = 0,05; **+0,02 (uma vez)**
com rotação e/ou bordas possivelmente obscurecidas (Effusion/Consolidation em zona "sugestivo"). Desvios do pedido,
por evidência: (1) **inspiração não alarga** — a contagem de arcos marca "possivelmente insuficiente" em 82% (151/185)
das frontais `rx.normal` do IU; (2) **"não avaliável" automático não foi ligado** — com técnica + bordas como gatilho,
49 de 75 imagens de cardiomegalia viravam "não avaliável" (o ICT sumiria justamente onde importa); o ramo existe em
`assess_ctr` mas nenhum gatilho o usa. Textos: nunca "normal" nem "exclui" ("não confirma nem afasta aumento da
silhueta cardíaca", isento no léxico). Pediatria: `findings` lê `age_months` por `getattr` (o campo em `schemas.py` e os
ganchos de `analyze.py` ficam com o integrador); "PA declarada" = `img.view_declared` (se existir) ou
`quality["incidência"]` com "tag DICOM" ou "declarada". O commit do integrador (0f5ca8a) recebe `declared_view` em
`analyze_image` mas não o grava na análise: sem o patch `B_analyze_declared_view.patch` (marca "PA (declarada)" quando a
incidência declarada coincide com a usada), PNG pediátrico com PA declarada sai como "ICT não avaliado". `age_bands.py` (protótipo da trilha pediátrica) não foi alterado nem usado:
as bandas pediátricas vêm do documento de pesquisa, como pedido.

Medida (IU dev, estudos completos do cache; "antes_R5" = regra até hoje reexpressa só como linha de base):
```
[B4] ICT de modelo (máx. das frontais nossas) vs rótulo cardiomegalia x rx.normal: n=269 pos=79 AUC=0.915 [0.872,0.953]
  corte 0.45: sens=0.962 [0.894, 0.987] (76/79) espec=0.611 [0.540, 0.677] (116/190)
  corte 0.47: sens=0.886 [0.797, 0.939] (70/79) espec=0.747 [0.681, 0.804] (142/190)
  corte 0.50: sens=0.772 [0.668, 0.851] (61/79) espec=0.911 [0.861, 0.943] (173/190)
  corte 0.53: sens=0.582 [0.472, 0.685] (46/79) espec=0.989 [0.962, 0.997] (188/190)
  corte 0.55: sens=0.380 [0.281, 0.490] (30/79) espec=0.995 [0.971, 0.999] (189/190)
  corte 0.60: sens=0.101 [0.052, 0.187] (8/79) espec=1.000 [0.980, 1.000] (190/190)
  corte a espec 0,90 (CV): sens=0.785 [0.682, 0.861] (62/79) espec=0.895 [0.843, 0.931] (170/190)
  antes_R5: limítrofe-ou-aumentado sens=0.772 [0.668, 0.851] (61/79) espec=0.911 [0.861, 0.943] (173/190) | aumentado(abnormal) sens=0.291 [0.203, 0.399] (23/79) espec=0.995 [0.971, 0.999] (189/190)
  bandas_R6: limítrofe-ou-aumentado sens=0.949 [0.877, 0.980] (75/79) espec=0.647 [0.577, 0.712] (123/190) | aumentado(abnormal) sens=0.038 [0.013, 0.106] (3/79) espec=0.995 [0.971, 0.999] (189/190)
  antes_R5_sem_heuristica_ap: limítrofe-ou-aumentado sens=0.772 [0.668, 0.851] (61/79) espec=0.911 [0.861, 0.943] (173/190) | aumentado(abnormal) sens=0.405 [0.304, 0.515] (32/79) espec=0.995 [0.971, 0.999] (189/190)
  bandas_R6_sem_heuristica_ap: limítrofe-ou-aumentado sens=0.962 [0.894, 0.987] (76/79) espec=0.600 [0.529, 0.667] (114/190) | aumentado(abnormal) sens=0.051 [0.020, 0.123] (4/79) espec=0.995 [0.971, 0.999] (189/190)
  incidência AP estimada (sem tag) em normais IU (manifesto: PA): 0.179 [0.131, 0.240] (34/190); em cardiomegalia: 0.215 [0.139, 0.318] (17/79)
  ... dos quais pela heurística de escápulas: 0.179 [0.131, 0.240] (34/190)
```

Leitura para o dono: as bandas aprovadas trocam especificidade por sensibilidade — "limítrofe ou aumentado" vai de
sens. 0,77/espec. 0,91 (corte 0,50) para **0,95/0,65**; meta do plano (sens ≥ 0,75 a espec ≥ 0,85) era atendida pelo
corte antigo e não pelas bandas. "Aumentado" (`abnormal`) fica raro (3/79), porque em PA exige técnica adequada e
bordas livres (no IU: rotação marcada em 35% dos normais; derrame "sugestivo" comum na cardiomegalia) e porque a
heurística de escápulas chama de AP 18% dos normais PA. Espec. de "aumentado" 0,995 (meta ≥ 0,95: ok). O ICT de modelo
por si tem AUC 0,915 [0,872–0,953] e mediana 0,438 nos normais (40% ≥ 0,45).

**Heurística AP por escápulas:** marca AP em **0,179 [0,131–0,240] (34/190)** dos normais IU (todos PA pelo protocolo)
> 10% → pela regra do plano, remover. Patch `B_analyze_ap_scapula_off.patch` (desliga por padrão). Efeito simulado:
"aumentado" sens. 0,291 → 0,405 com a regra R5; com as bandas R6, 0,038 → 0,051 e espec. de limítrofe-ou-aumentado
0,647 → 0,600 (mais PA = banda mais baixa). Sem padrão-ouro AP no IU, a sensibilidade da heurística para AP verdadeiro
não foi medida (o EPMC tem legendas AP/PA, mas o cache completo dessas figuras não foi feito).

**B4-(2) correção de viés na largura torácica/borda esquerda (JSRT/Montgomery): não feito** (sem tempo de máquina).

## Comandos (de `backend/`, nesta ordem)

```
python -m bench.rx_round2 counts --source iu
python -m bench.rx_round2 scores  --source iu   --workers 1        # 1.890 imagens, ~25 min nesta máquina
python -m bench.rx_round2 extract --source iu   --workers 2        # B0 completo: em andamento (retomável)
python -m bench.rx_round2 scores  --source epmc --workers 2        # 412 figuras de tórax, parte teste
python -m bench.rx_rules_eval calib --n-boot 500 --write           # B1 -> data/bench/rx_round2/tuning_new (copiado p/ bench/tuning)
python -m bench.rx_rules_eval calib --n-boot 100 --all-pathologies --out-dir /tmp/x   # avaliação das curvas não enviadas
python -m bench.rx_rules_eval epmc --config ../data/bench/rx_round2/tuning_new
python -m bench.rx_rules_eval effusion
python -m bench.rx_rules_eval normals --config <dir com os tuning antigos>   # "antes" (git show HEAD:backend/bench/tuning/...)
python -m bench.rx_rules_eval normals --cv --out-dir /tmp/cv                 # "depois", calibração reajustada por fold
python -m bench.rx_rules_eval geom
python -m bench.rx_rules_eval ctr
```
Ao completar o cache: rerodar `effusion`, `normals`, `geom`, `ctr` (números de B2–B4 mudam de N; B1 não depende do cache).


## Externo fraco — Europe PMC (figuras de tórax não laterais, parte "teste", 1 execução, descritivo)

412 figuras (`python -m bench.rx_round2 scores --source epmc` + `python -m bench.rx_rules_eval epmc`).
Só os alertas do modelo (o cache completo destas figuras não foi construído). Relatos de caso: a legenda não lista
todos os achados, então "dispara sem a legenda" **não é** taxa de falso-positivo — serve para ver deslocamento.
Figuras com algum alerta do modelo: antes 0.862 [0.825–0.892] (355/412); depois 0.917 [0.887–0.940] (378/412).

| Legenda (rótulo fraco) | antes: sens. | antes: dispara sem a legenda | depois: sens. | depois: dispara sem a legenda |
|---|---|---|---|---|
| effusion | 0.850 [0.756–0.912] (68/80) | 0.488 [0.435–0.542] (162/332) | 0.887 [0.800–0.940] (71/80) | 0.623 [0.570–0.674] (207/332) |
| cardiomegaly | 0.738 [0.589–0.847] (31/42) | 0.392 [0.344–0.443] (145/370) | 0.857 [0.722–0.933] (36/42) | 0.549 [0.498–0.599] (203/370) |
| consolidation | 0.821 [0.732–0.885] (78/95) | 0.653 [0.599–0.703] (207/317) | 0.863 [0.780–0.918] (82/95) | 0.741 [0.690–0.786] (235/317) |
| pneumothorax | 0.000 [0.000–0.117] (0/29) | 0.003 [0.000–0.015] (1/383) | 0.000 [0.000–0.117] (0/29) | 0.003 [0.000–0.015] (1/383) |
| atelectasis | 0.657 [0.492–0.792] (23/35) | 0.398 [0.350–0.448] (150/377) | 0.800 [0.641–0.900] (28/35) | 0.528 [0.477–0.578] (199/377) |

Leitura: a sensibilidade sobe um pouco (zona "possível"), à custa de mais disparos nas figuras sem a legenda
(+9 a +16 pontos percentuais). Os escores do TXRV nas figuras EPMC (webp comprimido, recortes) ficam deslocados para o platô 0,50
(mediana EPMC 0,50–0,51 em consolidação/atelectasia/pneumotórax vs 0,09–0,18 nos normais IU): os cortes de IU perto de
0,50 são frágeis fora do IU. Foi o que barrou a curva de pneumotórax (com ela: dispara em 0,475 [0,426–0,525] das
figuras sem a legenda; sem ela 0,003).


## Arquivos alterados / entregues

Código (lote B, exclusivos ou permitidos pelo plano):
- `backend/bench/rx_round2.py` — **reescrito (B0)**: sem `split_of` próprio (IU = dev; `cv_fold = sha1(estudo) % 5`;
  Europe PMC via `bench.splits`, com fallback no mesmo `hash_bucket` até o registro), amostra enriquecida fixa
  (1.759 estudos / 3.415 imagens), ordem de execução por camadas (frontais de normais/derrame/cardiomegalia primeiro,
  laterais por último), subcomando `scores` (passe rápido só-DenseNet) e `counts`; `--workers` padrão 2.
- `backend/bench/rx_rules_eval.py` — **novo**: `calib` (B1), `normals [--cv]` (B3), `effusion` (B2), `geom` (B3-2),
  `ctr` (B4), `epmc` (externo fraco). Recalcula achados com o código de produção a partir do cache.
- `backend/bench/calibrate_rx.py` — zona "possível" (`spec_possible`), cortes por CV (`cv_zones`), folds por estudo
  (`seed=None` → sha1), lista de patologias parametrizável, marca `rotulo_aproximado`.
- `backend/bench/tune_rx_thresholds.py` — `IU_RAW_TARGET`/`is_pos`/`is_normal` (rótulos crus do IU), `tune(..., pathologies)`.
- `backend/bench/tuning/rx_calibration.json` (v2, 5 patologias, com `raw_possible`) e `rx_thresholds.json` (novos pontos).
- `backend/app/rx/calibration.py` — `ZONE_POSSIBLE`, `ALERT_ZONES`; arquivo sem `raw_possible` = 3 zonas antigas.
- `backend/app/rx/measure.py` — `assess_ctr`/`CtrAssessment`, `CTR_BANDS`, `PED_BANDS`, `ict_half_width` (bandas
  aprovadas, intervalo, pediatria provisória); `normal_range` do ICT com as bandas.
- `backend/app/rx/findings.py` — rótulo "Possível X (≈ p%)"; grupo de opacidade num achado; **ICT por bandas (padrão)**
  com intervalo (`ctr_assessment`, `_ctr_findings`; códigos novos `rx.cardiothoracic_ratio_borderline` e
  `rx.cardiothoracic_ratio_not_assessed`); ramo pediátrico (parte `findings.py` de `pediatria_hooks.patch`, reescrita
  sobre as bandas do documento); limiares das regras geométricas lidos de `geometric_rules` (padrões = constantes
  antigas; enviado: desvio traqueal 4,1%).
- `backend/app/rx/ficha.py` (`ZONAS_COM_FATO` inclui "possivel"; fato `ict` por banda: REGRA só em "aumentado",
  ressalvas com o intervalo e a faixa; NAO_AVALIADO na pediatria fora da faixa), `backend/app/rx/laudo.py` (frases do
  ICT por banda com intervalo, em `_ict_clausula`; "possivel" sai como "possível"), `backend/app/rx/claim_check.py`
  (zonas de alerta sustentam a menção; cardiomegalia sustentada por ICT > 0,55), `backend/app/rx/laudo_validate.py`
  (constantes 0,45/0,55/0,60/0,02 e limites do intervalo do ICT têm lastro), `backend/app/rx/descricao_ia.py` (regra
  (4) do prompt com bandas/intervalo, sem "exclui"), `backend/app/llm/validate.py` (`_ctr_cardiomegaly`: > 0,55).
- Testes: `backend/tests/test_rx_findings_r6.py` (novo, 17 testes (+1 caso de PA declarada): zona possível, grupo de opacidade, bandas PA/AP,
  intervalo/alargamento, pediatria, ficha/laudo, claim_check, regras geométricas, folds B0); `test_rx_calibration.py`
  (pneumotórax só com ≥ 20 positivos; `raw_low ≤ raw_possible ≤ raw_high`); `test_rx_findings_ict.py` e
  `test_rx_ict_incerteza.py` atualizados para as bandas aprovadas (0,55 → limítrofe; "não confirma nem afasta").

Patches para o orquestrador (arquivos compartilhados; **não aplicados**):
- `docs/planning/patches/B_splits_europepmc.patch` — registra `europepmc_rx` (`patient_hash` por `^(PMC\d+)`, 70% dev).
  Aplica limpo no `splits.json` atual; insere no início de `sources` para não colidir com `G_splits_paxray_trainval.patch`.
  Atenção: `pediatria_extra_splits.patch` registra uma fonte `dev_only` com `id_regex` `PMC\d+_…` que casa os mesmos ids;
  o scanner de vazamento continua fail-closed (um id PMC que caia em "teste" aqui é acusado).
- `docs/planning/patches/B_analyze_declared_view.patch` — grava "PA (declarada)" em `quality["incidência"]` quando
  `declared_view` (pediatria) coincide com a incidência usada; necessário para o ICT pediátrico ≥ 60 meses sair.
- `docs/planning/patches/B_analyze_ap_scapula_off.patch` — desliga por padrão a heurística "escápulas sobre os pulmões →
  AP" em `analyze.py` (religável com `MEDLENS_RX_AP_SCAPULA=1`); motivo na seção B4.

Dados (git-ignorados): `data/bench/rx_round2/iu_xray.*.jsonl` + `npz/` (cache completo), `scores_iu_xray.*.jsonl`,
`scores_europepmc_rx.*.jsonl`, `tuning_new/` (saída do `calib --write`).


## Suíte

`cd backend && python -m pytest -o addopts="" -q` (suíte completa, com as bandas do ICT aprovadas como padrão e o ramo
pediátrico): **1705 passed, 16 skipped, 1 xfailed** (13 min). Os 7 testes de redação do ICT (ficha/laudo/descrição)
foram atualizados para as bandas aprovadas ("não confirma nem afasta", intervalo, corte 0,55 em PA / 0,60 em AP).


## Decisões do dono (finais, delegadas ao orquestrador) — alerta × observação

Data: 2026-12-16. (a) ICT na faixa **limítrofe** → **observação** (valor + intervalo, severidade "borderline", rótulo
"Observação: índice cardiotorácico na faixa limítrofe … ICT 0,47 (0,42–0,52)…"); **não** conta no orçamento de
alertas nem entra na Impressão; "aumentado" continua achado/alerta. (b) Escore do modelo **"sugestivo"** (espec. ≈ 0,90)
continua **alerta** (código `rx.model.<patologia>`); **"possível"** (espec. ≈ 0,85) vira **observação** com a
probabilidade: código novo `rx.model_possible.<patologia>` (mesmo padrão de `rx.model_indeterminate.`), rótulo
"Possível X (probabilidade calibrada ≈ p%) — observação do modelo, abaixo do corte de alerta".

Implementação: `app/rx/findings.py` (`CTR_OBSERVATION_CODE`, `MODEL_POSSIBLE_PREFIX`, `OBSERVATION_PREFIXES`,
`is_observation()`, `is_alert()`; lista ordenada com alertas antes das observações); `app/rx/ficha.py` (ressalva
`OBSERVACAO` no fato do ICT limítrofe e nos fatos de modelo "possivel", `ALERTA` nos "sugestivo"); `app/rx/laudo.py`
("Modelo auxiliar (alerta): possível X …" × "Modelo auxiliar (observação, abaixo do corte de alerta): possível X …";
ICT limítrofe "(observação, não alerta)" em Achados, nunca na Impressão); `app/rx/claim_check.py` (só comentário:
as duas zonas continuam sustentando a menção do texto da IA, pois ambas são exibidas). `bench/rx_rules_eval.py`:
`is_alert` = definição de produção; `is_alert_legacy` = definição anterior. Testes: `test_rx_findings_r6.py`,
`test_rx_laudo.py::test_rx_laudo_r6_alerta_x_observacao`.

**B3 refeito** (`cd backend && python -m bench.rx_rules_eval normals --cv --out-dir <scratch>`; 4,5 s). O cache B0
cresceu desde a seção B3 (agora 1.087–1.089 estudos, **517 `rx.normal`** com frontal nossa; a extração em segundo
plano ainda acrescentava estudos entre as execuções — os normais não mudaram). Mesmos achados, duas definições de
alerta (a "antes" recalculada com os códigos antigos, i.e. `rx.model_possible.*` contado como `rx.model.*`):

| IU dev, validação cruzada por estudo | antes (limítrofe e "possível" = alerta) | depois (= observação) |
|---|---|---|
| rx.normal **sem alerta** | 0,522 [0,479–0,565] (270/517) | **0,814 [0,779–0,845] (421/517)** |
| rx.normal sem achado abnormal / modelo sugestivo (def. do plano) | 0,834 [0,799–0,863] (431/517) | 0,834 [0,799–0,863] (431/517) |
| derrame: coberto por alerta | 0,833 [0,762–0,886] (115/138) | 0,790 [0,714–0,850] (109/138) |
| cardiomegalia: coberto por alerta | 0,973 [0,946–0,987] (256/263) | 0,837 [0,787–0,876] (220/263) |
| consolidação: coberto por alerta | 0,804 [0,675–0,890] (41/51) | 0,680 [0,542–0,792] (34/51) |
| atelectasia: coberto por alerta | 0,788 [0,697–0,857] (78/99) | 0,707 [0,611–0,788] (70/99) |
| derrame: nada exibido (nem alerta nem observação) | 0,072 (10/138) | 0,072 (10/138) — inalterado |

Disparos em normais depois: `rx.model.cardiomegaly` 37, `rx.model.atelectasis` 37, `rx.model.effusion` 16,
`rx.model.pneumonia` 15, `rx.model.consolidation` 11, `rx.cardiomegaly` 8, hemicúpulas 7+7, desvio traqueal 6.
As 182 observações de ICT limítrofe e as ~53 "possível" em normais continuam exibidas, como observação.
Leitura: a meta "normais sem alerta ≥ 0,75" passa a ser atingida (0,814); o preço é a cobertura **por alerta** dos alvos
(cardiomegalia −14 p.p., consolidação −12, atelectasia −8, derrame −4) — esses casos não somem: aparecem como
observação (o "nada exibido" não muda). Números IU são otimistas (TXRV 'all' treinou em OpenI).
