# Trilha R6 — G0: o CXAS serve como professor? (2026-12-16)

Ferramenta de apoio/ensino; não é dispositivo médico. Nada de IU/DICOM saiu desta máquina; overlays só em scratch (não versionados).

## Montagem
- venv novo `~/medlens-venvs/cxas` (`pip install cxas` = 0.1.2, torch 2.15 CPU/CUDA-wheels). Pesos `cmseibold/cxas-models` (M2F_anatomy_v2: frontal 175 MB + lateral 427 MB) **só baixaram depois de liberar `us.aws.cdn.hf.co` / `cas-server.xethub.hf.co` na rede do ambiente** (o proxy bloqueava o CDN do Hugging Face; também precisou `HF_HUB_DISABLE_XET=1` na 1ª tentativa). Anotado para o orquestrador: o ambiente "MedLens (ECG/RX datasets)" agora permite esses hosts.
- Amostra: seed 0 sobre `data/datasets/iu_xray/manifest.jsonl` (7.470 imagens), **vista PREVISTA** pelo nosso `detect_view_region` (PSPNet; 20 `chest_frontal` + 20 `chest_lateral`, as 20 primeiras de cada). Script: `backend/bench/cxas_g0.py` (`pick`, `overlay`, `sanity`).
- CXAS via `app/rx/cxas_runner.py` (CPU, 4 núcleos; `--view` forçado pela vista prevista). Overlays: coluna 1 imagem, coluna 2 caminho atual do app (`analyze_image`, com modelo, sem CXAS), coluna 3 CXAS. Julgados **olhando** as 10 folhas (4 imagens cada) antes de qualquer número.

## Latência e memória (CPU, 4 núcleos, máquina compartilhada)
| vista | carga | média/imagem | p95 | min–max | pico de RAM (processo) |
|---|---|---|---|---|---|
| frontal (n=20) | 3,2 s | **2,26 s** | 2,56 s | 1,87–2,65 s | ≈ 2,9 GB |
| perfil (n=20) | 3,2 s | **3,22 s** | 4,00 s | 2,50–4,05 s | ≈ 3,2 GB |
Viável como professor offline/uso local; não cabe no `medlens-api` (Vercel) — é justamente para isso que se destila para o aluno ONNX (≈ 0,15 s a 512, 1 thread, medido na arquitetura U-Net MobileNetV3, pesos aleatórios).

## Julgamento visual (sem verdade-terreno; "plausível" = forma e posição anatômicas coerentes com a imagem)
**Perfil (20/20 imagens vistas)**
| estrutura | plausível | observações |
|---|---|---|
| coração | 20/20 | contorno na sombra cardíaca anterior-inferior; em 2 casos (CXR3174, CXR628) generoso, ainda coerente |
| coluna | 20/20 | máscara larga: inclui elementos posteriores até quase o contorno cutâneo (não só corpos vertebrais); em CXR2918 invade a região lombar/dorso |
| esterno | 20/20 | faixa anterior fina; fragmentada em CXR2863/CXR1788 |
| traqueia | 19/20 | coluna de ar acima do arco; em 1 caso (CXR1329) curta |
| aorta | ≈ 18/20 | arco + descendente; 2 duvidosas (CXR3174, CXR3828: arco achatado/sobreposto à coluna) |
| caminho atual (heurística) | 0–3/20 coração e coluna | retângulos e elipse de prior, sem relação com a anatomia (confirma `RX-PERFIL-3D-NOTA`) |

**Frontal (20/20)**: pulmões D/E 20/20, coração 20/20 (levemente generoso à direita em alguns), coluna 20/20 (faixa ondulada, estreita), traqueia 20/20, aorta ≈ 17/20 (confunde-se com o contorno do mediastino superior), clavículas 20/20. Convenção de lado correta (pulmão direito do paciente = esquerda da imagem) em todas. Atenção: as máscaras de pulmão e de hemidiafragma do CXAS **se estendem por trás da cúpula** (convenção de rótulo de TC, igual ao PAX-Ray++): não são comparáveis em área/ICT às do PSPNet.

Sanidade automática (`cxas_g0.py sanity`): coração e coluna com área plausível, coluna posterior ao coração (perfil), esterno anterior, traqueia acima do coração, dois pulmões ao lado da coluna (frontal) → **40/40 passam** (checagens fracas; o juízo é o visual acima).

## Decisão (regra do plano: ≥ 16/20 coração e coluna; ≥ 12/20 traqueia/aorta)
Perfil: coração 20, coluna 20, traqueia 19, aorta ≈ 18 → **aprovado**. Frontal idem. ⇒ **G-B e G-A viram destilação professor→aluno** quando houver imagens reais para pseudo-rotular (CXAS dentro do Colab, em imagens públicas). Ressalvas: (1) "plausível" não é "exato" (coluna larga no perfil; aorta frontal); (2) a licença do aluno destilado herda o "research use only" do CXAS e os termos dos encoders (DINOv3/RAD-DINO) — decisão do dono (§3.6) antes de qualquer uso fora de pesquisa/ensino; (3) os números de PAX-Ray++ do `trilha_r2_cxas_log.md` não foram repetidos (citar o log).

**O que foi entregue nesta rodada para G-A/G-B** (notebooks 01/02): treino direto no PAX-Ray++ train/val (+ JSRT/Montgomery/Shenzhen no frontal) com os aumentos de G4 — o plano B do G0 e também o complemento da destilação. A destilação em si **não** foi implementada nos notebooks: para perfil não há imagens reais abertas; no PAX-Ray++ sintético o CXAS (treinado nele) não acrescenta nada aos rótulos de TC. Passo seguinte recomendado: cache de pseudo-rótulos do CXAS em frontais reais públicos (NIH ChestX-ray14) lido por `datasets.Cache` como fonte `dev_only` (o formato já comporta rótulo parcial por canal).

## Classes do CXAS (≙ PAX-Ray++, 159) e o que mapeia para o app
Detalhe e mapeamento do preset "estendido": `backend/train_rx/config.py` (`PAX_NAMES`, `EXTRA`, `UNAVAILABLE`) e `notebooks/README.md`. Não existem nas 159 classes: brônquios principais, hilo, vasos pulmonares periféricos, úmero. Carina/hilo existem só como **landmarks** do `LandmarkDetector` (`cmseibold/cxr-landmarks`, `cxas/landmarks/data/landmarks.csv`), não como máscara — não testado aqui.
