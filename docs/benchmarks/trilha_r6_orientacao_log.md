# Trilha R6 — orientação do perfil de tórax sem tag (lado da coluna na imagem)

Data: 2026-12-16. Código: `backend/app/rx/seg_heuristic.py` (`lateral_orientation`, `_orientation_cues`, uso em
`segment_chest_lateral`). Testes: `backend/tests/test_rx_lateral_orientation.py` (fantomas sintéticos).
Patch proposto (não aplicado, arquivo de outro dono): `docs/planning/patches/lateral_orientation_uncertain_analyze.patch`.

## Problema

Sem tag DICOM (`PatientOrientation`), a regra antiga comparava o brilho das faixas logo fora do campo pulmonar
(o lado mais denso seria o posterior). Um úmero elevado do lado anterior enganou-a nos 2 perfis pediátricos reais
do usuário. A alternativa por periodicidade vertebral (`lateral_orientation_periodicity.patch`) acertou esses 2 casos,
mas caiu no PAX-Ray++ (4/8 vs 7/8 numa rodada parcial) e no dev real abaixo (63 %, ver abaixo): **não adotada**.

## Dados

| conjunto | N | rótulo | uso |
|---|---|---|---|
| IU X-ray, imagens que o detector de vista chama LATERAL (cache `data/bench/rx_round2`, rodada sem tag com modelos) | 93 → 89 válidas (4 excluídas: 2 frontais, 1 perfil deitado 90°, 1 ilegível) | lado da coluna rotulado olhando miniaturas (folhas de contato de 12) | dev/test 50/50 por hash md5 do estudo (`group`): dev 50, test 39 |
| casos do usuário (perfil pediátrico, 2) | 2 | coluna à direita (inspeção) | checagem; nunca versionados |
| PAX-Ray++ lateral (`rx_masks_other`) | 400 | centróide da máscara de coluna vs esterno | checagem sintética separada (portão de aceitação), sem tuning |

Observações: no IU real 86/89 têm coluna à direita; no PAX-Ray++ 400/400 à esquerda. Para não premiar viés de lado,
toda regra foi avaliada também com as imagens **espelhadas** (rótulo invertido); todas as pistas são antissimétricas
e os números com espelho coincidem com os originais. Entradas: IU = imagem do cache (384 px) + campo pulmonar do
cache como `lung_hint`; usuário = `s`/hint capturados na chamada real de `segment_chest_lateral` (PSPNet ligado);
PAX = `autocrop`+`to_work` sem hint (PSPNet lento demais na máquina compartilhada); subconjunto PAX com hint real: 23.

## Pistas (positivo = coluna à direita da imagem)

| pista | ideia | acerto isolado IU dev (N=50) | PAX (N=400) |
|---|---|---|---|
| `notch` | o coração recorta o campo pulmonar na parte ântero-inferior (fecho convexo − pulmão) | 88 % | 67 % |
| `recess` | recesso costofrênico posterior mais baixo | 84 % | 47 % |
| `lowdens` | metade inferior do campo mais densa do lado anterior (coração) | 80 % | 52 % |
| `bright` (regra antiga, sobre o campo por sinal) | faixa fora do pulmão mais densa atrás | 76 % | 82 % |
| periodicidade vertebral (patch) | perfil vertical periódico | 63 % | — |
| `wall`, `apex`, `bright_low` | espessura da parede, ápice, brilho só no terço inferior | 48 %, 74 %, 42 % | — |

Combinação: cada pista dividida pela mediana de |valor| no dev, recortada em ±2 e somada. **Indeterminado** quando
|escore| < 0,5, ou menos de 2 pistas concordam com o sinal, ou não concordam mais do que discordam (limiar varrido no
dev; no dev toda a faixa 0–1,5 deu 100 % de precisão, escolhido 0,5). Campo pulmonar das pistas:
`seg_lateral.lung_field(s, hint)` (sinal de imagem guiado pela PSPNet), com fallback para o hint e Otsu.

Seleção: a soma das 4 pistas foi a melhor no dev (98 %), mas **reprovou no portão PAX** (74,2 % vs 82,5 % da regra
antiga). O recesso depende da postura (PAX vem de TC em decúbito; lactentes também são radiografados deitados),
então foi zerado (peso 0, ainda calculado). Entre as variantes empatadas no dev (92 %) — `bright`×2 com 4 pistas, ou
3 pistas sem recesso — escolhi a de 3 pistas pelo argumento de postura, decidido antes de olhar o teste dessa
comparação; ressalva: a tabela de variantes foi impressa com a coluna de teste ao lado (B daria 82,1 % no teste).

## Resultados (regra adotada: notch + lowdens + bright, banda 0,5)

IC 95 % de Wilson. "antiga recalculada" = a mesma regra de faixa da produção, com as mesmas entradas da nova.

| conjunto | antiga (produção, registro do cache) | antiga recalculada | **nova (palpite)** | nova: decididas / precisão |
|---|---|---|---|---|
| IU dev (N=50) | 31/50 = 62,0 % | 38/50 = 76,0 % [62,6–85,7] | **46/50 = 92,0 %** [81,2–96,8] | 40/50; 40/40 = 100 % [91,2–100] |
| **IU test (N=39)** | 19/39 = 48,7 % [33,9–63,8] | 22/39 = 56,4 % [41,0–70,7] | **34/39 = 87,2 %** [73,3–94,4] | 34/39; 32/34 = 94,1 % [80,9–98,4] |
| IU test + espelho (N=78) | — | 44/78 = 56,4 % | 68/78 = 87,2 % [78,0–92,9] | 68/78; 64/68 = 94,1 % |
| usuário (N=2) | 0/2 | 0/2 | **2/2** [34,2–100] | 2/2; 2/2 |
| usuário + espelho (N=4) | — | 0/4 | 4/4 | 4/4; 4/4 |
| PAX-Ray++ (N=400, sem hint) | — | 330/400 = 82,5 % [78,5–85,9]¹ | **338/400 = 84,5 %** [80,6–87,7] | 238/400; 219/238 = 92,0 % [87,9–94,8] |
| PAX-Ray++ + espelho (N=800) | — | — | 690/800 = 86,2 % [83,7–88,5] | 477/800; 439/477 = 92,0 % |
| PAX-Ray++ com hint PSPNet real (N=23) | — | 20/23 = 87,0 % [67,9–95,5] | 21/23 = 91,3 % [73,2–97,6] | 12/23; 12/12 = 100 % |

¹ regra de faixa sobre o mesmo campo pulmonar por sinal; sem hint, a regra antiga literal (Otsu `find_single_dark`)
não acha pulmão em 338/400 e daria 11,5 % — não é comparação justa. 13/400 PAX ficam sem campo pulmonar na nova (contam
como erro). Rodada parcial anterior do orquestrador com `analyze_image` completo: antiga 39/43.

Pareado (McNemar exato, antiga recalculada vs nova): IU test 1 vs 13 discordantes, p = 0,0018; IU dev 2 vs 10,
p = 0,039; PAX 27 vs 35 (diferença +2,0 pp, n.s.).

**Critério de adoção**: nova ≥ antiga no IU test (87,2 % vs 56,4 %) e não pior que −2 pp no PAX (+2,0 pp; +4,3 pp no
subconjunto com hint). **Adotada.**

## Comportamento novo

- Com tag `PatientOrientation`: inalterado (tag manda, `_posterior_conf = 1`).
- Sem tag e pistas concordantes: lado estimado, `_posterior_conf = 1`.
- Sem tag e indeterminado: `_posterior` = melhor palpite (o recorte de coração/traqueia ainda precisa de um lado),
  `_posterior_conf = 0` e **coluna e esterno não são devolvidos** (não posicionar priors num lado chutado).
- `analyze.py` ainda escreve "coluna à X (estimada)" mesmo quando incerto: ver o patch proposto
  `lateral_orientation_uncertain_analyze.patch` (qualidade "INCERTA — …" + nota).

## Limitações

- IU tem só 3 perfis com coluna à esquerda (dev 2, test 1); o espelhamento cobre a simetria da regra, não a
  anatomia de filmes realmente invertidos. Rotulagem por uma pessoa (visual, miniaturas).
- IU entrou com o campo pulmonar do cache (saída do `seg_lateral`) e imagem a 384 px, não a `s` exata da produção;
  os 2 casos do usuário e os 23 PAX com hint usam a entrada exata.
- No teste, 2 erros com confiança (CXR1043, CXR3338: faixa clara e recorte cardíaco ambos do lado errado, só
  `lowdens` certo) — precisão decidida 94 %, não 100 %. Os outros 3 erros do palpite ficaram "indeterminados".
- Pediatria: só 2 casos reais. Lactentes em decúbito podem não ter o recorte cardíaco típico; o desfecho
  "indeterminado" é a salvaguarda.

Scripts (scratchpad, não versionados): `orient/build.py`, `orient/evalo.py`, `orient/rep.py`, `orient/final.py`,
rótulos em `orient/iu_labels.json`.
