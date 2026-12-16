# Repositórios abertos úteis ao leitor de RX (MedLens)

Data: 2026-12-16. Escopo: só RX (ECG fora). Lido antes: `docs/PLAN.md`, `docs/benchmarks/rx.md`, `rx_fix_log.md`, `docs/research/rx_ferramentas.md`, `docs/benchmarks/trilha_r2_cxas_log.md`, `docs/RX-PERFIL-3D-NOTA.md`, `RETOMADA.md`.

## Método e limites desta pesquisa

- Clones rasos (somente leitura, nada executado) em `scratchpad/scout/`: cxas, hybridgnet, chexmask (CheXmask-U), torchxrayvision, medsam, sam-med2d, nnunet, totalsegmentator, x2ct, perx2ct, diffdrr, tigre, deepdrr, radialog, radfm, medgemma, radgraph, rrgscorers (falhou: sem repo público com esse nome), chexbert, cxrmate. LICENSE lida no arquivo; data = último commit do clone.
- **A API de busca do GitHub está bloqueada nesta sessão** (`gh api search` e `repos/...` fora do escopo): **estrelas não foram obtidas** ("n/d"). Pesos e licenças do Hugging Face foram lidos pela API do HF (campo de licença + README do card).
- Legenda: **[V]** lido no repo/card nesta pesquisa; **[M]** conhecimento prévio, reconfirmar. Licença "nenhuma" = todos os direitos reservados, só ideias.
- Estimativas de tempo em CPU (4 núcleos) são palpites [M], salvo onde há bench do projeto.

## Já em uso / já avaliado no projeto (não recomendar de novo)

- **CXAS** (MIT código+pesos [V], `M2F_anatomy_v2`, frontal 187 e lateral 177 classes) já está integrado como opcional: `MEDLENS_RX_CXAS=1`, `backend/app/rx/seg_cxas.py` + `cxas_runner.py` (subprocesso, venv próprio), com bench `bench/cxas_bench.py`. Dice PA em PAX-Ray++ sintético: coração 0,950, aorta 0,897 vs PSPNet 0,810/0,179. A integração só **preenche** estruturas que a PSPNet/heurística não produz e fica desligada por padrão (ressalvas de licença dos encoders DINOv3/RAD-DINO e de PAX-Ray++ CC BY-NC já registradas em `trilha_r2_cxas_log.md`).
- **torchxrayvision**: PSPNet, DenseNet, calibração isotônica (`rx/calibration.py`, `bench/calibrate_rx.py`) já adotados.
- Os 5 já avaliados pelo orquestrador entram na tabela com veredito.

## Top 10 ranqueado

| # | Item | Recomendação | Esforço | Risco |
|---|---|---|---|---|
| 1 | CXAS: **landmarks + medidas + perfil** (parte ainda não usada) | **Adotar/estender** (já em uso parcial) | S-M | baixo |
| 2 | DiffDRR (+ TotalSegmentator) para gerar PA+perfil sintéticos e GT de CT | **Adotar** (só dev/bench) | M | médio (licença dos CTs) |
| 3 | RadGraph + CheXpert labeler (+ CheXbert) para avaliar laudos Claude vs IU | **Adotar** (bench) | S-M | baixo |
| 4 | RAD-DINO (embeddings) para OOD, triagem de região e sonda linear | **Adaptar** | M | médio (licença "pesquisa") |
| 5 | CheXmask-U / HybridGNet (pesos HF) como QC de forma + incerteza | **Adaptar ideia**; usar só em subprocesso se necessário | M | médio (GPL-3) |
| 6 | MedGemma 1.5 4B (segunda opinião opcional) | **Adaptar** (flag, desligado) | M | médio (termos HAI-DEF, lento) |
| 7 | CheXagent-2-3b (MIT no HF) e variantes SRRG | **Adaptar** (comparação offline) | M | médio (CPU lento) |
| 8 | ianpan/bone-age (Apache-2.0) | **Adotar** como plug-in `rx/msk.py` | S-M | baixo-médio (demonstração) |
| 9 | MedSAM (Apache-2.0) | **Adaptar**: segmentação com prompt (caixa) para não-tórax | M | médio |
| 10 | CXRMate (Apache-2.0) | **Adaptar ideia** (baseline de laudo em CPU) | M | médio |

### 1. CXAS, partes ainda não aproveitadas
- URL https://github.com/ConstantinSeibold/ChestXRayAnatomySegmentation; estrelas n/d; último commit 2026-12-14 [V]; LICENSE.txt MIT [V]; pesos `cmseibold/cxas-models` e `cmseibold/cxr-landmarks`, MIT no card [V], "pesquisa, não dispositivo médico".
- README [V] descreve: 132 **landmarks nomeados** (carina, curso da traqueia, ápices, hilos, cúpulas, costelas, vértebras), módulo de **medidas** frontal/lateral (nível costal da cúpula `rib_level`, achatamento da cúpula `dome_height_lat`, `haller_index` com PA+perfil), **registro** de imagens a referência comum (frontal e perfil) e saída DICOM. Roda em CPU ("everything also runs on a CPU"; ~0,8 GB UNet, venv ~1,6 GB).
- Encaixe: `cxas_runner.py` hoje só devolve máscaras (não chama `LandmarkDetector`). Adicionar o detector de landmarks gera: (a) eixo vertical comum PA/perfil por **carina, ápices e cúpulas reais** para `recon3d` (hoje alinhado por heurística; ver `RX-PERFIL-3D-NOTA.md`: perfil com coração IoU 0,44, traqueia ausente em 20/36); (b) contagem de arcos/inspiração; (c) desvio traqueal. Substitui a heurística de landmarks de `rx/measure.py` quando a flag estiver ligada.
- Esforço S-M; risco: licença dos encoders e dos dados (já registrada), tempo de inferência em CPU (medir com `cxas_bench --stage latency`).

### 2. DiffDRR (+ TotalSegmentator, TIGRE como alternativa)
- DiffDRR https://github.com/eigenvivek/DiffDRR; n/d; commit 2026-10-12; **MIT** [V]; PyTorch puro, roda em CPU (lento mas viável em 256^2). TotalSegmentator https://github.com/wasserth/TotalSegmentator, commit 2026-11-17, **Apache-2.0** código [V] (pesos de algumas tarefas têm licença comercial separada [M]). TIGRE https://github.com/CERN/TIGRE, commit 2026-12-15, **BSD-3** [V] (GPU/CUDA, CPU limitado). DeepDRR (arcadelab): **GPL-3** [V] -> evitar.
- Valor: o projeto tem 3D só como aproximação e **nenhum par PA+perfil real com GT 3D**. Pipeline: TC (qualquer conjunto aberto) -> DiffDRR em 0° e 90° (PA + perfil) -> TotalSegmentator no TC dá rótulos de pulmão/coração/costelas/coluna/aorta/traqueia, projetados nas mesmas 2 vistas e comparados à malha de `recon3d` (Dice 3D, distância de Hausdorff). Também gera pares com GT limpo para o perfil (hoje o GT é pseudo-rótulo PAX-Ray++ CC BY-NC).
- Encaixe: só `backend/bench/` (novo `bench/recon3d_drr.py`); nada vai ao runtime. Esforço M. Risco: a licença do conjunto de TC (verificar antes: LIDC/CT-RATE têm termos próprios [M]); DRR é sintético (não substitui RX clínico real, como a nota D3 já avisa).

### 3. Métricas de laudo: RadGraph, CheXpert labeler, CheXbert
- RadGraph https://github.com/Stanford-AIMI/radgraph, commit 2026-07-10, **MIT** [V]; CheXpert labeler (regras) https://github.com/stanfordmlgroup/chexpert-labeler, **MIT** [V]; CheXbert https://github.com/stanfordmlgroup/CheXbert, licença em `LICENSE.pdf` (não texto; tratar como acadêmica/NC até ler) [V parcial], checkpoint em download à parte.
- Encaixe: novo `bench/report_eval.py`: comparar a "descrição completa" do Claude (L1 de RX, campos `descricao_completa`) com os laudos IU: F1 de rótulos CheXpert (por patologia, 14 rótulos), RadGraph-F1 (entidades/relações) e, se a licença permitir, CheXbert. Dá a primeira métrica objetiva do laudo, hoje inexistente. Rodam em CPU (BERT-base). Ressalva: laudo IU tem estilo diferente; usar F1 por rótulo, não BLEU. Esforço S-M; risco baixo (só bench). Pesos do RadGraph: conferir termos (PhysioNet/HF) [M].

### 4. RAD-DINO (Microsoft)
- https://huggingface.co/microsoft/rad-dino; 66k downloads; atualizado 2026-05-12; licença MIT no card, mas "compartilhado só para pesquisa" [V]. ViT-B/14, CPU ok (~0,5-1 s/imagem [M]).
- Encaixe: (a) **detector fora de distribuição / não-RX** barato (distância ao centróide de embeddings de tórax) antes da PSPNet, substituindo parte da heurística de região em `rx/view.py`; (b) sonda linear (logistic regression) para região (tórax/abdome/mão/joelho/coluna) e incidência com poucos rótulos; (c) já é encoder do CXAS lateral. Esforço M; risco: cláusula de pesquisa.

### 5. CheXmask-U / HybridGNet
- https://github.com/mcosarinsky/CheXmask-U (commit 2026-06-22, **GPL-3** [V]); HybridGNet https://github.com/ngaggion/HybridGNet (commit 2023-08-27, **GPL-3** [V], pesos no Google Drive; CheXmask-U migrou pesos para HF `mcosarinsky/CheXmask-U` [V]). CheXmask (dados) via PhysioNet, credenciado.
- Valor: segmentação de pulmão/coração/clavícula por **grafo de landmarks** (formas plausíveis) **com incerteza por vértice**. Útil como QC do ICT (o ICT só vale com coração de modelo, R1) e para marcar máscaras inseguras. Só frontal, não resolve o perfil. GPL-3: só como ideia ou subprocesso isolado, nunca importar no backend distribuído. Esforço M.

### 6. MedGemma 1.5 4B-it
- https://github.com/google-health/medgemma (Apache-2.0 código [V], commit 2026-12-10); pesos `google/medgemma-1.5-4b-it`: 75k downloads, **gated**, licença "Health AI Developer Foundations" (README: "o modelo é licenciado pelos termos HAI-DEF") [V]. 4B, imagem 896 px: em CPU, minutos por laudo [M].
- Encaixe: segunda opinião **opcional** em `app/llm/` (provider local, flag desligada), para comparação lado a lado com Claude no bench; **nunca** como fonte única. Também útil como juiz barato offline. Risco: termos HAI-DEF (uso clínico exige validação própria), alucinação, tempo.

### 7. CheXagent-2-3b
- https://huggingface.co/StanfordAIMI/CheXagent-2-3b (MIT, 6k downloads, 2026-01-21) e `-srrg-findings`/`-srrg-impression` (MIT) [V]; o 8B antigo não declara licença. 3B, CPU muito lento (minutos) [M].
- Encaixe: baseline de comparação nos bench de laudo; a variante SRRG (laudo estruturado por seção) inspira o esquema `findings` do prompt. Substitui o MAIRA-2 (licença `msrla`, pesquisa [V]) como baseline permissivo. Esforço M; risco: confiabilidade clínica e CPU.

### 8. ianpan/bone-age
- https://huggingface.co/ianpan/bone-age; **Apache-2.0**, atualizado 2026-11-08, 601 downloads [V]. Card: "demonstração e pesquisa, NÃO aprovado por agência regulatória" [V]; há `bone-age-crop` (Apache-2.0) para recorte da mão. Roda em CPU (código usa `cuda if available else cpu`) [V].
- Encaixe: `rx/msk.py` (ponto de extensão já previsto no plano): mão/punho PA -> idade óssea em meses, com aviso de ensino e IC amplo. Esforço S-M; risco: pouca validação externa, medir no RSNA/Digital Hand Atlas antes de expor. Outros do mesmo autor sem licença no card: `chest-x-ray-basic` (ver tabela), `pneumothorax-cxr`.

### 9. MedSAM
- https://github.com/bowang-lab/MedSAM (Apache-2.0 [V], commit 2025-05-07); pesos `wanglab/medsam-vit-base` (Apache-2.0, 14k downloads) [V]; ViT-B ~91M parâmetros [M], encoder 1024^2 em CPU ~10-30 s/imagem, depois cada caixa é instantânea [M]. Variante MedSAM2 está em CC BY-SA 4.0 [V].
- Encaixe: **abdome, ossos, coluna, pelve** não têm segmentador aberto (lacuna do PLAN). Segmentação interativa: o usuário (ou o Claude visão) fornece uma caixa/ponto por estrutura; o backend devolve máscara + medida (comprimento, ângulo). Entra como `rx/seg_prompt.py` + endpoint e botão "delimitar estrutura" no `RX Viewer`. Risco: qualidade em RX simples varia (treino principalmente TC/RM/endoscopia), exige validação.
- SAM-Med2D (OpenGVLab, Apache-2.0, commit 2024-06-18 [V]): alternativa; pesos em Drive; sem vantagem clara.

### 10. CXRMate / CXRMate-RRG24
- https://github.com/aehrc/cxrmate (Apache-2.0 [V], commit 2025-02-20); pesos `aehrc/cxrmate-tf` Apache-2.0 [V], encoder-decoder pequeno treinado em MIMIC-CXR (frontal + lateral + estudo anterior). CPU viável (dezenas de segundos) [M].
- Encaixe: baseline de laudo **leve** em CPU e fonte da ideia "laudo condicionado a vários estudos/vistas" (nosso upload de pasta). Treinado em MIMIC (termos PhysioNet para uso dos dados; pesos Apache). Não usar como laudo final.

## Tabela de tudo que foi checado

| Item | URL | Licença (LICENSE) | Pesos | CPU | Veredito |
|---|---|---|---|---|---|
| **robocorp/example-x-ray-image-processing** (já avaliado) | github.com/robocorp/example-x-ray-image-processing | n/d | nenhum | trivial | Pular: filtros de brinquedo |
| **Saurabh-66/2D-X-ray-to-3D-Bone-Reconstruction** (já avaliado) | github.com/Saurabh-66/... | nenhuma | nenhum | n/a | Ideia apenas: rede de ocupação biplanar tipo X2BR |
| **shree-aru/xray-3d-converter** (já avaliado) | github.com/shree-aru/xray-3d-converter | nenhuma | MiDaS | médio | Pular: pseudo-profundidade, baixo valor |
| **SAX-NeRF** (já avaliado) | github.com/caiyuanhao1998/SAX-NeRF | MIT | por caso | pesado | Pular para 3D; só ideia do pipeline de DRR |
| **VoxelRadAI_Terminal / RadGenis** (já avaliado) | github.com/Hitheshkaranth/VoxelRadAI_Terminal | nenhuma | n/a | n/a | Só ideias de UX |
| CXAS | ConstantinSeibold/ChestXRayAnatomySegmentation | MIT [V] | MIT (HF) | sim, lento | **Em uso (opcional)**; estender com landmarks/medidas (#1) |
| torchxrayvision | mlmed/torchxrayvision | Apache-2.0; pesos CC-BY (modelos), baselines "ver cada um" [V] | sim | sim | **Em uso**; ver baselines `riken` (idade), `jfhealthcare`, `chexpert` como alternativas de classificação; revisar licença de cada |
| HybridGNet | ngaggion/HybridGNet | GPL-3 [V] | Drive | sim | Adaptar ideia (#5) |
| CheXmask-U | mcosarinsky/CheXmask-U | GPL-3 [V] | HF | sim | Adaptar ideia (#5) |
| ianpan/chest-x-ray-basic | HF | **sem licença no card** [V] | safetensors | sim (EffNetV2-S + UNet) | Pulmão/coração (Dice ~0,95) **e classificador AP/PA/perfil 99,4%** (treinado em CheXpert+NIH+CheXmask): bom benchmark para `view.py`; sem licença, só testar offline e pedir autorização ao autor |
| MedSAM | bowang-lab/MedSAM | Apache-2.0 [V] | Apache-2.0 | lento | Adaptar (#9) |
| SAM-Med2D | OpenGVLab/SAM-Med2D | Apache-2.0 [V] | Drive | lento | Pular, redundante |
| nnU-Net v2 | MIC-DKFZ/nnUNet | Apache-2.0 [V] | n/a (framework) | treino inviável em CPU | Só se houver GPU/nuvem para treinar perfil com DRR+TotalSeg; hoje pular |
| TotalSegmentator | wasserth/TotalSegmentator | Apache-2.0; pesos parcialmente comerciais [M] | sim | TC apenas | Usar só no bench (#2), não em RX |
| X2CT-GAN (kylekma/X2CT) | github.com/kylekma/X2CT | LGPL [V] | terceiros | lento | Pular: falha em RX reais |
| PerX2CT | dek924/PerX2CT | repo sem LICENSE [V]; pesos CC BY-NC 4.0 (HF `KAISTEdlab/PerX2CT`) [V] | sim | minutos | Pular: NC e treinado em DRR sintético |
| DiffDRR | eigenvivek/DiffDRR | MIT [V] | n/a | sim | **Adotar no bench** (#2) |
| TIGRE | CERN/TIGRE | BSD-3 [V] | n/a | GPU preferido | Alternativa ao DiffDRR |
| DeepDRR | arcadelab/deepdrr | GPL-3 [V] | n/a | GPU | Pular (GPL) |
| MedGemma | google-health/medgemma | código Apache-2.0; pesos HAI-DEF, gated [V] | sim | minutos | Adaptar opcional (#6) |
| MAIRA-2 | HF microsoft/maira-2 | `msrla` (pesquisa) [V] | 7B | inviável | Pular |
| CheXagent-2-3b | HF StanfordAIMI | MIT (card) [V] | 3B | muito lento | Adaptar (#7) |
| RaDialog | ChantalMP/RaDialog | sem LICENSE no repo [V] | HF fora do ar/indisponível na checagem | pesado (LLM 7B) | Pular |
| RadFM | chaoyi-wu/RadFM | código MIT [V]; pesos HF sem licença declarada, 14B | sim | inviável | Pular |
| CXRMate | aehrc/cxrmate | Apache-2.0 [V] | Apache-2.0 | viável | Adaptar ideia (#10) |
| RAD-DINO | HF microsoft/rad-dino | MIT, "só pesquisa" [V] | sim | sim | Adaptar (#4) |
| RadGraph | Stanford-AIMI/radgraph | MIT [V] | conferir termos [M] | sim | Adotar bench (#3) |
| CheXpert labeler | stanfordmlgroup/chexpert-labeler | MIT [V] | n/a (regras) | sim | Adotar bench (#3) |
| CheXbert | stanfordmlgroup/CheXbert | LICENSE.pdf (acadêmica) [V parcial] | Box | sim | Só se a licença permitir |
| ianpan/bone-age | HF | Apache-2.0 [V] | sim | sim | Adotar plug-in (#8) |
| Modelos de fratura no HF (ex.: `Hemgg/bone-fracture-detection-using-xray`, `yakshpanchal/bone-fracture-resnet50`) | HF | Apache-2.0/MIT no card [V] | sim | sim | Pular: poucos downloads, dados de treino/validação não documentados; se quiser fratura, treinar sobre FracAtlas/MURA com avaliação própria |
| MURA (dataset/modelos) | stanfordmlgroup / competição | termos de pesquisa [M] | sem pesos oficiais | n/a | Dataset útil para avaliar; sem modelo pronto confiável |
| Knee OA (KL): `solure/knee-oa-models`, `aagatti/nnunet_knee` (MIT, segmentação de joelho) | HF | sem licença / MIT [V] | sim | variável | Não verificado em detalhe; baixa tração. Pendente |
| Escoliose/Cobb: `smonizzzz/scoliosis-hrnet`, `MalaikaAltaf15j/ScoliosisAi` | HF | MIT [V] | 0 downloads | n/d | Pular até haver validação; Cobb pode sair do CXAS (landmarks de coluna) |
| Costelas: `poornanandnaik24/CXR_Rib_Segmentation` | HF | MIT [V] | 0 downloads | n/d | Pular; CXAS já cobre costelas |
| VinDr-CXR (detecção com caixas) | physionet.org/vindr-cxr | PhysioNet (credenciado) [M] | sem pesos oficiais | n/a | Dataset para calibrar localização; modelos comunitários `aysangh/medsiglip-*-vindr` com licença "other": pular |
| cornerstone3D | cornerstonejs/cornerstone3D | MIT [V] | n/a | frontend | Evolução do RX Viewer (janela/nível, medidas, MPR do 3D); esforço L, fazer depois |
| OHIF Viewers | OHIF/Viewers | MIT [V] | n/a | frontend | Referência de UX e de DICOMweb; não embutir (grande) |
| highdicom | ImagingDataCommons/highdicom | MIT [V] | n/a | backend | **Adotar quando houver export**: DICOM SR (achados/medidas) e DICOM SEG (máscaras) a partir dos resultados; S-M |
| dcmjs | dcmjs-org/dcmjs | n/c (não lido) [M] | n/a | frontend | Opcional |
| MIMIC-code / MIMIC-CXR | MIT-LCP/mimic-code | MIT [V] | n/a | n/a | Só utilitários; dados exigem credenciamento PhysioNet |

## Lacunas que continuam sem solução aberta e confiável
1. **Perfil sem GT real**: CXAS cobre, mas o bench do projeto é sintético (PAX-Ray++); precisamos de um pequeno conjunto de perfis reais anotados (mesmo 20-30) para validar.
2. **Abdome e MSK**: sem segmentador pronto; MedSAM com prompt + Claude visão é o caminho mais honesto. Fratura, KL de joelho e Cobb: nada com licença clara e validação externa; manter heurística/Claude com aviso.
3. **Laudo fundamentado**: nenhum modelo aberto serve em CPU como fonte única; o melhor ganho imediato é **medir** o laudo Claude (item 3), não trocar de modelo.
4. **3D**: nenhum método aprendido aberto é permissivo e confiável em RX real; o casco visual + landmarks do CXAS (item 1) e a validação por DRR (item 2) são o caminho de menor risco.

## Ordem sugerida de execução
1. (#1) landmarks CXAS no runner, medir ganho no alinhamento 3D e na inspiração. 2. (#3) `report_eval` para ter métrica de laudo. 3. (#2) bench DRR com TC aberto para validar `recon3d`. 4. (#8, #9) plug-ins para não-tórax. 5. (#4-#7, #10) experimentos opcionais atrás de flag.
