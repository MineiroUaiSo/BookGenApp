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

<!-- B0 -->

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

<!-- B2 -->

<!-- B3 -->

<!-- B4 -->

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
- `backend/app/rx/findings.py` — rótulo "Possível X (≈ p%)"; grupo de opacidade num achado; **bandas de ICT da pesquisa
  atrás de flag** (`MEDLENS_RX_CTR_BANDS=research` ou `ctr_bands.mode` no `rx_thresholds.json`; **padrão `legacy`** =
  comportamento atual; código novo `rx.cardiothoracic_ratio_borderline` só no modo research); limiares das regras
  geométricas lidos de `geometric_rules` (padrões = constantes antigas).
- `backend/app/rx/ficha.py` (`ZONAS_COM_FATO` inclui "possivel"), `backend/app/rx/laudo.py` ("possivel" sai como
  "possível", igual a "sugestivo"), `backend/app/rx/claim_check.py` (as duas zonas de alerta sustentam a menção) —
  uma linha cada, consequência direta da zona nova.
- Testes: `backend/tests/test_rx_findings_r6.py` (novo, 15 testes); `test_rx_calibration.py` (arquivo enviado pode ter
  pneumotórax só com ≥ 20 positivos; `raw_low ≤ raw_possible ≤ raw_high`).

Patches para o orquestrador (arquivos compartilhados; **não aplicados**):
- `docs/planning/patches/B_splits_europepmc.patch` — registra `europepmc_rx` (`patient_hash` por `^(PMC\d+)`, 70% dev).
  Aplica limpo no `splits.json` atual; insere no início de `sources` para não colidir com `G_splits_paxray_trainval.patch`.
  Atenção: `pediatria_extra_splits.patch` registra uma fonte `dev_only` com `id_regex` `PMC\d+_…` que casa os mesmos ids;
  o scanner de vazamento continua fail-closed (um id PMC que caia em "teste" aqui é acusado).
- `docs/planning/patches/B_analyze_ap_scapula_off.patch` — desliga por padrão a heurística "escápulas sobre os pulmões →
  AP" em `analyze.py` (religável com `MEDLENS_RX_AP_SCAPULA=1`); motivo na seção B4.

Dados (git-ignorados): `data/bench/rx_round2/iu_xray.*.jsonl` + `npz/` (cache completo), `scores_iu_xray.*.jsonl`,
`scores_europepmc_rx.*.jsonl`, `tuning_new/` (saída do `calib --write`).

