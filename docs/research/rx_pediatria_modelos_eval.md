# RX pediátrico: comparação de segmentadores (PSPNet x CXAS x MedT/GatedAxialUNet pediátricos)

Data: 2026-12-16. Uso pessoal e ensino (licenças não comerciais aceitas, registradas abaixo). Conjunto: as 35 crianças de `data/datasets/pediatria_rx` (ver `rx_pediatria_validacao.md`; incidência corrigida na §2.1 de lá: 20 PA, 11 AP, 4 sem marcador). Tudo offline, CPU, nada ligado ao app.

**Resumo:** nenhum modelo pediátrico aberto supera o caminho atual (PSPNet) em pulmão, em nenhuma faixa etária. O MedT pediátrico do pTB_LungRegionExtractor é **pior** que a PSPNet (Dice de pulmão 0,776 x 0,830; em 1-5 a 0,679 x 0,756) e não traz coração. O CXAS (já integrado como opcional) tem pulmão com outra convenção (inclui pulmão retrocardíaco e recessos), mas **o coração do CXAS é melhor**: Dice 0,906 x 0,892 e **MAE do ICT 0,009 x 0,015** (n=17, PA, 4-17 a; IC 95% da diferença de MAE -0,011 a -0,002; melhor em 13/17). Recomendação: não ligar MedT; atrás do portão pediátrico (>= 5 a, PA), quando `MEDLENS_RX_CXAS=1`, calcular o ICT com **coração do CXAS + pulmões da PSPNet** (MAE 0,0087). Em < 5 a e em AP continua sem evidência: ICT segue bloqueado.

## 1. O que foi rodado e como

| Modelo | Origem / licença | Como foi carregado | Saída |
|---|---|---|---|
| **PSPNet** (caminho atual) | torchxrayvision (ChestX-Det), já em uso | máscaras candidatas já geradas pelo app (`candidates/`) | pulmões D/E + coração |
| **CXAS** `M2F_anatomy_v2` | MIT código e pesos; ressalvas já registradas (encoders, PAX-Ray++ CC BY-NC) | venv próprio `~/medlens-venvs/cxas` via `app/rx/cxas_runner.py` (código do projeto), `--view frontal`, entrada <= 1024 px | ~187 classes frontais; usados pulmões D/E + coração |
| **MedT** e **GatedAxialUNet** (pTB_LungRegionExtractor, pesos AP) | código MedT MIT; **pesos e repositório CC BY-NC-SA 4.0** | arquitetura copiada (`axialnet.py`, revisado: só `nn.Module`); `torch.load(weights_only=True)`, `strict=True`; pickle inspecionado (só `OrderedDict` + tensores) | pulmões (união, sem lado, sem coração) |

Pré-processamento MedT idêntico ao `test.py` deles: CLAHE (skimage) no recorte -> resize 256x256 -> uint8 -> 3 canais /255 -> canal 1 dos logits >= 0,5 (sem softmax, como no original). **Recorte:** o original recorta o tórax com um YOLOv5 (arquivo `.pt` = modelo inteiro em pickle, exige código do ultralytics/yolov5 (AGPL-3.0) e `weights_only=False`): **não foi carregado**. No lugar, recorte pela caixa dos pulmões da PSPNet + 8 % de margem (`psp`). Variante sem recorte (`full`) testada em 8 imagens: péssima (Dice 0,51, ICT com erro 0,17), confirma que o modelo depende do recorte. `_pp` = 2 maiores componentes + preencher buracos (diferença desprezível). O nnU-Net deles (1,4 GB, Google Drive) não foi baixado.

Métrica: Dice contra a referência (Montgomery: pulmões NLM + coração Brioso 2023; Shenzhen: pulmões Stirenko, só união), mesmo código do bench (`bench.rx_bench.dice_iou`, `ctr_from_masks`, `width_of`), 1024 px. ICT só em Montgomery (todas PA). "|dW|" = erro relativo da largura torácica (largura máxima da máscara de pulmão; denominador do ICT), que independe da convenção medial.

**Convenção da referência:** as máscaras de pulmão de Montgomery/Shenzhen excluem a área sobreposta ao coração/mediastino (e, em lactentes do Shenzhen, um vão mediastinal muito largo). CXAS (rótulos vindos de TC) e GatedAxialUNet incluem o pulmão retrocardíaco e os recessos abaixo da cúpula; isso derruba o Dice sem ser erro anatômico. Por isso há também a coluna "sem coração" (pulmão previsto menos o coração do próprio modelo; para MedT/Gated, menos o coração da PSPNet), que aproxima a convenção da referência. A PSPNet foi treinada na mesma convenção da referência, o que a favorece no Dice de pulmão.

## 2. Resultados (média / pior; N = imagens)

### 2.1 Pulmão (Dice), por faixa

| Modelo | 1-5 a (n=10; 9 AP) | 5-12 a (n=12) | 12-18 a (n=13) | Todas (n=35) | AP (n=11) | PA (n=20) |
|---|---|---|---|---|---|---|
| **PSPNet** | **0,756** / 0,639 | **0,842** / 0,800 | **0,876** / 0,834 | **0,830** / 0,639 | 0,753 | 0,866 |
| CXAS | 0,677 / 0,571 | 0,728 / 0,694 | 0,751 / 0,686 | 0,722 / 0,571 | 0,676 | 0,739 |
| MedT pTB (recorte PSPNet) | 0,679 / 0,524 | 0,795 / 0,721 | 0,832 / 0,790 | 0,776 / 0,524 | 0,675 | 0,821 |
| GatedAxialUNet pTB | 0,686 / 0,526 | 0,778 / 0,714 | 0,792 / 0,750 | 0,757 / 0,526 | 0,687 | 0,788 |
| MedT pTB sem recorte (n=8) | 0,292 (n=1) | 0,514 (n=6) | 0,795 (n=1) | 0,521 / 0,292 | - | 0,521 |

Convenção harmonizada ("sem coração"):

| Modelo | 1-5 a | 5-12 a | 12-18 a | Todas |
|---|---|---|---|---|
| **PSPNet sem coração** | **0,850** / 0,768 | **0,923** / 0,864 | **0,947** / 0,917 | **0,911** |
| CXAS sem coração | 0,756 / 0,678 | 0,807 / 0,762 | 0,818 / 0,776 | 0,796 |
| MedT sem coração | 0,733 / 0,600 | 0,856 / 0,771 | 0,881 / 0,850 | 0,830 |
| Gated sem coração | 0,744 / 0,596 | 0,840 / 0,769 | 0,843 / 0,808 | 0,814 |

Pareado em 1-5 a (mesmas 10 imagens, ambos sem coração): MedT -0,116 (melhor em 1/10), Gated -0,105 (1/10), CXAS -0,093 (1/10) contra a PSPNet.

Largura torácica, |erro relativo| médio (1-5 / 5-12 / 12-18 a): PSPNet 0,014 / 0,014 / 0,011; **CXAS 0,009 / 0,009 / 0,006**; MedT 0,044 / 0,013 / 0,015 (superestima +1,7 %); Gated 0,035 / 0,016 / 0,024.

### 2.2 Coração e ICT (só Montgomery, todas PA, 4 a 17 anos)

| Modelo | 1-5 a (n=1, 4 a) | 5-12 a (n=8) | 12-18 a (n=8) | Todas (n=17) |
|---|---|---|---|---|
| Dice coração PSPNet | 0,930 | 0,864 / 0,752 | 0,915 / 0,876 | 0,892 / 0,752 |
| **Dice coração CXAS** | 0,948 | **0,892** / 0,805 | 0,914 / 0,851 | **0,906** / 0,805 |
| MAE ICT PSPNet | 0,003 | 0,016 | 0,016 | 0,015 (viés -0,011; 2 com erro > 0,03) |
| **MAE ICT CXAS** | 0,001 | **0,010** | **0,008** | **0,009** (viés +0,001; 0 com erro > 0,03) |
| MAE ICT coração CXAS + pulmões PSPNet | | | | **0,0087** (máx 0,022) |
| MAE ICT coração PSPNet + pulmões CXAS | | | | 0,017 |
| MAE ICT coração PSPNet + pulmões MedT / Gated | | | | 0,018 / 0,024 |

Diferença CXAS - PSPNet (bootstrap por imagem, 5000): MAE do ICT -0,0063 (IC 95% -0,011 a -0,002), melhor em 13/17; Dice do coração +0,014 (IC 95% +0,001 a +0,028), melhor em 10/17. O ganho vem do **coração**, não do pulmão (trocar só os pulmões não ajuda).

### 2.3 Crianças em AP (sem coração de referência)

Nas 11 AP do Shenzhen (12 a 72 meses) o ICT do CXAS é em média **0,518** e o da PSPNet **0,467** (CXAS maior em 11/11; até +0,11 em CHNCXR_0178). Sem coração de referência não há como saber qual está certo: o coração do CXAS em lactente desce até a cúpula e fica mais largo; o da PSPNet fica alto/estreito. Fica para a revisão do médico (planilha `rx_pediatria_revisao.csv` + `overlays_modelos/`). Lembrete: em AP o ICT aparente é maior de verdade (ampliação), então nenhum dos dois pode ser comparado com corte de PA.

## 3. Casos do usuário (qualitativo, sem referência)

Imagens e overlays só no scratchpad desta sessão (não versionados, não enviados). PSPNet, MedT, Gated e CXAS:

- **Caso 1** (criança pequena, AP/PA não informado, filme inclui abdome): PSPNet ICT 0,477; CXAS 0,525; MedT + coração PSPNet 0,465; Gated 0,449. PSPNet: pulmões bem delimitados, coração alto e um pouco estreito à esquerda. CXAS: coração mais largo e mais baixo (cruza a cúpula). MedT: contorno serrilhado nos seios costofrênicos; Gated: contornos "quadrados", descendo abaixo da cúpula direita.
- **Caso 2** (escolar/adolescente, PA): PSPNet 0,380; CXAS 0,388; MedT 0,376; Gated 0,368. Todos concordam no ICT (diferença <= 0,02). MedT tem buracos (base esquerda, retrocardíaco); CXAS desce aos recessos posteriores (convenção de TC); PSPNet o mais limpo.

Leitura: no adolescente os modelos convergem; na criança pequena o desacordo do ICT (0,45 a 0,53) é do tamanho do próprio corte clínico, o que reforça manter o ICT bloqueado < 5 a.

## 4. O que serve melhor para crianças

1. **Pulmão:** PSPNet, em todas as faixas, inclusive 1-5 a (contra a referência e no olho). O MedT "pediátrico" não ajuda: foi treinado em pTB europeu/africano com recorte YOLO e convenção própria (região pulmonar para extração de zonas de TB, inclui mediastino em parte); sem o YOLO original e fora do domínio dele, piora. Não resolve o problema do timo (o vão mediastinal superior em lactentes continua estreito em todos os modelos).
2. **Coração / ICT (>= 4-5 a, PA):** CXAS é um pouco melhor e mais estável (nenhum erro > 0,03). N=17, uma fonte (Montgomery), sem cardiopatia: evidência fraca, mas consistente com o bench adulto (coração CXAS 0,950 x 0,810 em PAX-Ray++).
3. **< 5 anos e AP:** nenhum modelo tem evidência; o desacordo entre modelos é grande (0,05 de ICT em média). Sem coração de referência pediátrico pequeno não há como escolher.

## 5. Licenças

- **pTB_LungRegionExtractor (MedT/Gated):** CC BY-NC-SA 4.0. Uso pessoal/ensino permitido; **ShareAlike**: qualquer derivado (pesos ajustados, código adaptado) teria de sair CC BY-NC-SA, contaminando o módulo pediátrico. O detector YOLOv5 deles depende do ultralytics/yolov5 (AGPL-3.0) e de pickle completo (`weights_only=False`). Como não traz ganho, **não vale o custo de licença nem de segurança**.
- **CXAS:** MIT (código e pesos), já integrado como opcional e desligado por padrão; mantêm-se as ressalvas registradas em `trilha_r2_cxas_log.md` (encoders, dados PAX-Ray++ CC BY-NC). Nada novo de licença ao usá-lo no portão pediátrico.
- **PSPNet/torchxrayvision:** já em uso; nada muda.

## 6. Recomendação (o que ligar atrás do portão pediátrico)

1. **Não ligar MedT/GatedAxialUNet.** Descartar (pior em todas as faixas, sem coração, licença NC-SA, YOLO AGPL/pickle).
2. **Pulmões: manter PSPNet** em todas as idades.
3. **ICT pediátrico (quando liberado, >= 60 meses e PA declarada):** com `MEDLENS_RX_CXAS=1`, usar **coração do CXAS + pulmões da PSPNet** para o ICT. Ponto de integração: hoje `seg_cxas.fill_masks` só **preenche** chaves que faltam (`analyze.py` ~l. 292-295), então o coração do CXAS nunca substitui o da PSPNet; é preciso uma regra "preferir coração CXAS para o ICT quando o portão pediátrico estiver ativo". Não fiz patch: depende do `age_months` proposto em `docs/planning/patches/pediatria_hooks.patch` (não aplicado) e mexe em `analyze.py` (arquivo compartilhado). Sem o flag, PSPNet (MAE 0,015, também dentro do critério <= 0,03).
4. **< 60 meses e AP:** ICT continua "não avaliado nesta faixa". O desacordo de modelos (0,05) e a ampliação da AP impedem emitir número.
5. Custo: CXAS levou ~60-65 s por imagem nesta CPU (4 núcleos, compartilhada com outros processos) e foi **morto por memória** com a imagem original de Montgomery (4020x4892); com entrada <= 1024 px rodou. Garantir que o runner sempre receba imagem reduzida.

## 7. Limites

- N=35; coração de referência só em 17 (todas PA, 1 < 5 a); IC só para a diferença CXAS x PSPNet no ICT/coração. Nada confirmatório; tudo no conjunto inteiro (sem separar dev/test, pois não houve ajuste).
- Dice de pulmão depende da convenção da referência (favorece a PSPNet); por isso a tabela "sem coração" e a largura torácica.
- MedT avaliado sem o YOLO original (recorte substituto pela PSPNet); pode haver uma perda vinda disso, mas a variante sem recorte foi muito pior e o recorte PSPNet já é bem justo.
- Incidência por rótulo fraco (marcador gravado).

## 8. Arquivos (não versionados; `data/` está no .gitignore)

- `data/datasets/pediatria_rx/overlays_modelos/<id>.png`: referência | PSPNet | MedT | Gated | CXAS lado a lado (35).
- `data/datasets/pediatria_rx/eval_modelos/`: `eval_summary.json`, `eval_paired.json`, `eval_rows.json` (por imagem), máscaras MedT/Gated/CXAS e os scripts (`run_medt.py`, `evaluate.py`, `cx_union.py`, `overlay.py`).
- Manifest com `view` corrigido; patch do colector `docs/planning/patches/pediatria_view.patch` (não aplicado).
