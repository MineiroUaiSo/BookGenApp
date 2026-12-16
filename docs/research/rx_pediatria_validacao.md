# RX pediátrico: conjunto de validação da segmentação (pulmões, coração) e do ICT

Data: 2026-12-16. Uso pessoal e ensino (licenças não comerciais aceitas, registradas por item). Pendência de origem: RETOMADA.md, "(F1) ICT pediátrico exige segmentação ONNX". Hoje o modo pediátrico do app não emite ICT; este documento define como medir se a segmentação frontal já serve em crianças antes de liberar.

**Resumo honesto:** não achei, com o acesso desta sessão, nenhum conjunto aberto de RX pediátrico com máscara de coração e idade. O que existe de verdade é o subconjunto de crianças (< 18 anos) de Montgomery e Shenzhen, que já estavam no disco: **35 imagens frontais (20 PA, 11 AP, 4 sem marcador de incidência; ver §2.1), 17 com máscara de coração de referência (Montgomery, todas PA) e 35 com máscara de pulmão de referência**. Zero lactentes (< 12 meses) e só 10 crianças de 1 a 5 anos. É um conjunto pequeno, útil para um primeiro corte e para achar modos de falha, não para liberar o recurso sozinho (critérios na seção 6).

## 1. O que foi pesquisado

Rede desta sessão: liberados Zenodo, GitHub (API), PhysioNet, huggingface.co (só páginas/API). **Bloqueados:** data.mendeley.com, api.figshare.com, kaggle.com, nihcc.app.box.com, datasets-server.huggingface.co e o CDN de arquivos do Hugging Face (cas-server.xethub.hf.co, us.aws.cdn.hf.co). Consequência: o Kermany/Guangzhou (Mendeley) e os espelhos dele no HF/Kaggle não são baixáveis aqui. Open-i: robots.txt proíbe (já registrado em DATASETS.md).

| Conjunto | Acesso | Licença | Tamanho | Máscaras | Idade | Situação |
|---|---|---|---|---|---|---|
| Montgomery (NLM) + coração/clavícula Brioso (Zenodo 8108809) | já no disco | NLM pesquisa; máscaras CC BY 4.0 | 138 imgs (17 < 18 a) | pulmões + **coração** | anos inteiros (leitura NLM) | **USADO** |
| Shenzhen No.3 (NLM) + pulmões Stirenko (Zenodo 14059288) | já no disco | NLM pesquisa; máscaras CC BY-NC-SA 4.0 (só não comercial) | 395 com máscara (18 < 18 a) | só pulmões (lado do paciente não confiável: usar união) | anos/meses (leitura NLM) | **USADO** |
| Kermany/Guangzhou pneumonia pediátrica (Mendeley rscbjbr9sj) | Mendeley bloqueado; espelhos HF só com LFS (bloqueado) | CC BY 4.0 | ~5,8 mil imgs | nenhuma | só coorte "1 a 5 anos" (artigo), sem idade por imagem | **não baixável aqui**; sem máscara de qualquer forma |
| Derivados do Kermany (Zenodo 15542446 "ASCE") | Zenodo OK | CC BY 4.0 | 931 MB | **não são máscaras**: imagens recoloridas e segmentadas pelo método dos autores | n/d | descartado (imagem alterada, sem GT) |
| Zenodo 18241541/18241637 (pneumonia PA+perfil, 2026) | OK | CC BY 4.0 | ~230 MB cada | nenhuma | descrição não diz idade/pediatria | não verificado como pediátrico; sem máscara; não baixado |
| VinDr-PCXR / PediCXR (PhysioNet 1.0.0) | **credenciada** (Restricted Health Data License 1.5.0, DUA) | restrita | 9.125 estudos | só caixas de achados (36 achados, 15 doenças), **sem máscaras** | sim (DICOM) | só relatório; o dono precisa de credencial |
| CheXmask (PhysioNet 0.4) | máscaras abertas (CC BY 4.0) | CC BY 4.0 | 15,6 GB zip | pulmões+coração gerados pelo HybridGNet (**não é padrão-ouro**) | fontes: ChestX-ray8 (inclui crianças), CheXpert, MIMIC, PadChest, VinDr-CXR | não é fonte pediátrica dedicada; imagens vêm de bases fora do alcance; descartado |
| PAX-Ray++ | já no disco | CC BY-NC 4.0 | 4 GB | pseudo-rótulos de TC adulta | adulto | não serve |
| GitHub/Zenodo/HF (buscas por "pediatric chest x-ray segmentation/heart/CTR") | OK | n/d | n/d | nenhum conjunto de máscaras pediátricas encontrado (só repositórios de classificação/U-Net de pulmão sobre o Kermany, sem dados) | n/d | nada para baixar |

Nenhum conjunto aberto com rótulos de ICT em crianças foi encontrado. O ICT de referência aqui sai das máscaras de coração e pulmão (mesma definição do bench: largura do coração / largura dos pulmões em pixels), só para Montgomery.

## 2. O que foi baixado/montado

`data/datasets/pediatria_rx/` (87 MB, cota de 3 GB respeitada). Nada novo foi baixado da rede: o subconjunto vem de `montgomery` e `shenzhen` já locais (colector `backend/medlens_data/collectors/pediatria_rx.py`, comandos `build` e `candidates`; usa `Record`/`write_manifest` sem alterá-los). Conteúdo: `images/`, `masks/<id>/` (referência), `candidates/<id>/` (saída do modelo), `overlays/<id>.png`, `manifest.jsonl`, `results.json`.

Campos por registro (`Record.extra`): `age_months` (anos inteiros x 12 = limite inferior; "16mo" = 16), `age_years_completed`, `age_band`, `sex`, `patient_id`, `masks` (caminhos; chaves `left_lung`/`right_lung`/`heart` pelo lado do PACIENTE, direita do paciente = esquerda da imagem; Shenzhen só `lungs`), `mask_origin`, `masks_are_ground_truth`, `origin_source`, `origin_split`, `split_proposed`, `orientation`, `view_original`, `view_source`, `view_is_weak_label` (ver §2.1). Verificação de orientação: o centroide horizontal do coração fica à direita da imagem em 35/35 imagens (esperado em PA sem dextrocardia). Atribuição e licença por item vêm dos manifests de origem (Montgomery: não redistribuir fora do grupo de pesquisa).

Contagem (imagens; < 18 anos; frontais, normal ou TB; incidência na §2.1):

| Faixa | Montgomery (pulmão+coração) | Shenzhen (só pulmão) | Total |
|---|---|---|---|
| 0 a 1 a (< 12 m) | 0 | 0 | **0** |
| 1 a 5 a | 1 | 9 | 10 |
| 5 a 12 a | 8 | 4 | 12 |
| 12 a 18 a | 8 | 5 | 13 |
| **Total** | **17** | **18** | **35** (33 pacientes) |

Por rótulo: 27 normais, 8 TB. Montgomery 0264/0313/0316 (M, 15-16 a, mesma lesão LSE) tratados como um paciente. Excluídos os de 18 anos completos (fora da faixa 0..215 meses do app).

### 2.1 Incidência (AP x PA) corrigida em 2026-12-16

O colector gravou `view="PA"` em todas as 35. Está **errado para 11 do Shenzhen**: a imagem traz marcador gravado "ap" ao lado do "L" no canto superior direito. Conferido a olho em recortes da metade superior de cada uma das 35 imagens; o manifest agora tem `view` corrigido (`AP`/`PA`/`unknown`), o valor antigo em `extra.view_original` e a origem da leitura em `extra.view_source` (`view_is_weak_label=true`: leitura de marcador, não revisada por médico). Montgomery: "PA ERECT" gravado nas 17.

| Faixa | PA | AP | sem marcador (`unknown`) |
|---|---|---|---|
| 1 a 5 a | 1 (Montgomery 0060, 4 a) | **9** (Shenzhen, 12 a 36 m) | 0 |
| 5 a 12 a | 9 (8 Montgomery + CHNCXR_0265) | 2 (CHNCXR_0155, 0313; 5 e 6 a) | 1 (CHNCXR_0368) |
| 12 a 18 a | 10 (8 Montgomery + CHNCXR_0306, 0598) | 0 | 3 (CHNCXR_0278, 0444, 0607) |
| **Total** | **20** | **11** | **4** |

AP: CHNCXR_0074, 0075, 0076, 0115, 0155, 0169, 0178, 0228, 0297, 0303, 0313. As 4 sem marcador só têm "R"; escápulas fora dos campos pulmonares sugerem PA, mas ficam `unknown` por não haver marcador.

Consequências:
- **Toda criança < 4 anos deste conjunto é AP.** Em AP (e em decúbito, comum no lactente) o coração fica mais longe do detector e é ampliado; o ICT aparente sobe (o corte clássico de 0,50 é de PA em adulto). Logo: (a) nenhum ICT dessas imagens pode ser comparado com corte de PA; (b) "coração candidato largo" em 1 a 3 anos (§4) mistura erro do modelo com efeito real da incidência AP.
- O coração de referência só existe em Montgomery, **todo PA, com 1 único caso < 5 anos (4 a)**. Portanto o efeito AP sobre o ICT **não é mensurável neste conjunto**; o MAE do ICT da §4 vale só para PA >= 4 anos.
- `age_bands.ap_prior` (< 48 m -> AP) acerta 29/31 contra estes rótulos, mas o limiar foi escolhido nos mesmos dados (ver `repos_rx_pediatria.md` §4).
- Patch para o colector não voltar a gravar "PA" fixo: `docs/planning/patches/pediatria_view.patch` (não aplicado).

## 3. Conjunto de referência com máscaras CANDIDATAS (etapa 3)

Meta de 60 a 100 imagens não é atingível sem Kermany/NIH (bloqueados) e sem credencial VinDr-PCXR: o teto honesto hoje é 35. Para as 18 imagens do Shenzhen, que não têm coração de referência, e também para todas as outras (comparação), o pipeline do app (`app.rx.analyze_image`, PSPNet do torchxrayvision, CPU) gerou máscaras **candidatas** de pulmão e coração. CXAS (venv próprio) não foi rodado: fica como segunda opinião opcional.

- Overlays: `data/datasets/pediatria_rx/overlays/<id>.png` (verde = pulmão de referência, azul = coração de referência quando existe, vermelho = coração candidato, amarelo = pulmão candidato; D/E do paciente marcados).
- Planilha de revisão: `docs/research/rx_pediatria_revisao.csv` (separador `;`, UTF-8, 35 linhas). Colunas a preencher pelo médico: decisão (aceitar / corrigir / rejeitar), `ctr_corrigido_pelo_medico`, problema observado (timo, rotação, inspiração, outro), observações. Toda linha traz o aviso "máscara candidata = saída de modelo; não é verdade-terreno até revisada".
- Regra: máscara candidata nunca entra como padrão-ouro nem em número de Dice "oficial". Só vira referência depois de "aceitar/corrigir" pelo médico dono.

## 4. Primeira medição (pipeline atual, n=35, preliminar, não é critério)

Dice contra referência (média / pior):

| Estrutura | 1-5 a | 5-12 a | 12-18 a | Todas |
|---|---|---|---|---|
| Pulmões | n=10: 0,756 / 0,639 | n=12: 0,842 / 0,800 | n=13: 0,876 / 0,834 | n=35 |
| Coração (só Montgomery) | n=1: 0,930 | n=8: 0,864 / 0,752 | n=8: 0,915 / 0,876 | n=17: 0,892 / 0,752 |

Montgomery: pulmões 0,871; Shenzhen: pulmões 0,791 (crianças pequenas pesam). MAE do ICT (medida pelas máscaras previstas vs. máscaras de referência, Montgomery n=17): 5-12 a 0,016; 12-18 a 0,016; 1-5 a 0,003 (n=1). Ou seja, em escolares e adolescentes a segmentação está próxima da de adultos.

Modo de falha visível (Shenzhen, lactentes e pré-escolares): o pulmão previsto invade o mediastino superior (timo) e o coração candidato fica largo/baixo (exemplo `CHNCXR_0075_0`, 1 ano). Dice de pulmão 0,64 a 0,73 em vários de 1 a 3 anos. Em AP de lactente o ICT pelo método atual não é confiável: não há coração de referência abaixo de 4 anos para provar o contrário. As 9 imagens de 1-3 anos são todas AP (§2.1): o "coração largo" é em parte ampliação real da incidência, não só erro de segmentação. Comparação de modelos (PSPNet x CXAS x MedT pediátrico): `docs/research/rx_pediatria_modelos_eval.md`.

## 5. Divisão dev/teste proposta (por paciente)

Reaproveita o hash por paciente já congelado em `splits.json` para Montgomery/Shenzhen (mesmos ids, mesmo bucket), para não criar vazamento. Regra conservadora: um paciente só é "test" se todos os seus ids de origem forem test. Resultado: **dev 26, test 9** (test: 5 com coração de referência, 4 só pulmão; 1-5 a: 2; 5-12 a: 4; 12-18 a: 3). Como é conjunto só de avaliação, "dev" serve para escolher limiar/regra e olhar falhas, "test" roda uma vez no fim. Patch proposto (não aplicado): `docs/planning/patches/pediatria_splits.patch` (`git apply --check` passa). Aviso: teste com 9 imagens é pouco para qualquer IC estreito; por isso os critérios abaixo exigem mais dados.

## 6. Protocolo de avaliação e critérios para liberar

Medidas (por faixa etária 0-1, 1-5, 5-12, 12-18 e por fonte): Dice e IoU de pulmões (união, e por lado só onde o lado é confiável: Montgomery), Dice do coração, **MAE do ICT** (|ICT previsto - ICT de referência|) e viés (média com sinal), taxa de classificação errada de cardiomegalia pelo limiar etário (referência clínica pediátrica, ver P-CLIN-1), % de imagens sem coração ou com máscara implausível, e latência. IC 95% por bootstrap por paciente.

Modos de falha a registrar e estratificar: timo (silhueta mediastinal alargada em lactente), rotação (clavículas/processos espinhosos assimétricos), inspiração ruim (menos de 8 arcos posteriores; coração parece maior), incidência AP vs PA (AP aumenta o ICT aparente), pulmões pequenos e coração relativamente maior, derrame/consolidação que apaga a borda do coração, dextrocardia, cateteres/sondas, hiperinsuflação, desvio de recorte (imagem que não é tórax).

Critérios mínimos propostos para destravar segmentação/ICT pediátricos (por faixa liberada; se a faixa não atinge, fica bloqueada e o app diz "ICT não avaliado nesta faixa"):

1. N mínimo com coração revisado por médico (referência ou candidata aceita/corrigida): **>= 30 por faixa**, em pelo menos 2 fontes/equipamentos; hoje há 0 (0-1 a), 1 (1-5 a), 8 (5-12 a), 8 (12-18 a).
2. Dice mediano do coração >= 0,88 e do pulmão >= 0,92 por faixa, com limite inferior do IC 95% >= 0,85 (coração) / 0,90 (pulmão).
3. MAE do ICT <= 0,03 e viés dentro de +/- 0,02 por faixa; <= 5% das imagens com erro de ICT > 0,06.
4. 0% de máscara "silenciosamente errada": falhas (timo, rotação, inspiração) devem cair em `confiavel=false`/"conferir", nunca em ICT confiante. Medir a taxa de captura dessas falhas pelo controle de qualidade.
5. Teste (split test) rodado uma única vez, relatado à parte.

Estado hoje contra os critérios: 5-12 e 12-18 a estão perto (Dice coração 0,86-0,92; MAE 0,016), mas N=8 não satisfaz o item 1; 1-5 a e < 1 a **não** têm evidência (pulmão 0,64-0,91 e falha de timo visível). Recomendação: manter o ICT pediátrico desligado até haver conjunto maior; se for ligar algo antes, só >= 5 anos, rotulado BETA com "estimativa; conferir", e nunca em AP/lactente.

## 7. O que o dono precisa fazer

1. **Revisar** a planilha `docs/research/rx_pediatria_revisao.csv` e os overlays (35 linhas; prioridade: as 18 do Shenzhen, que não têm coração de referência, e as de 1-5 a). Preencher decisão, ICT corrigido e problema observado. Sem isso nada vira padrão-ouro.
2. **Credencial PhysioNet** para VinDr-PCXR (assinar a DUA 1.5.0): traz idade e 9.125 estudos pediátricos reais (só caixas de achados; não tem máscara, então ainda exigiria revisão de coração em ~100 amostras estratificadas, o que o dono ou um colega pediatra/radiologista pode fazer com os overlays gerados pelo mesmo colector).
3. **Liberar hosts** (se quiser ampliar): data.mendeley.com (Kermany/Guangzhou, CC BY 4.0, ~5,8 mil imgs de 1-5 anos, sem máscara e sem idade por imagem, serviria para a amostra candidata de 1-5 a) e o CDN de arquivos do Hugging Face (cas-server.xethub.hf.co, us.aws.cdn.hf.co), ou baixar o Kermany em outro computador e copiar para `data/datasets/`. Também ChestX-ray14 (NIH, tem pacientes pediátricos com idade) por outro caminho.
4. Decidir o limiar clínico de cardiomegalia por idade (P-CLIN-1: referência pediátrica validada), pois sem ele o MAE do ICT não vira erro de classificação.
5. Aplicar o patch de splits (ou rejeitar) e confirmar que o conjunto fica só para avaliação (Montgomery não pode ser redistribuído fora do grupo).

## 8. Limites desta entrega

- 35 imagens, nenhuma < 12 meses, 10 de 1 a 5 anos; ICT de referência só em 17 (Montgomery, 4 a 17 anos). Montgomery/Shenzhen são pacientes com TB ou normais de adultos jovens e crianças em hospitais da China e dos EUA: pouca variedade de doença cardíaca e nenhuma cardiopatia congênita.
- Idades em anos inteiros; "meses = anos x 12" é limite inferior.
- Incidência: 11 AP / 20 PA / 4 sem marcador, lida a olho nos marcadores gravados (rótulo fraco). Todo ICT de referência é de PA; nenhum de AP.
- Lado dos pulmões do Shenzhen não é confiável (imagens espelhadas); só a união foi usada.
- Máscaras de coração Brioso 2023 são referência publicada, não revisadas por nós; vale a mesma auditoria visual no overlay.

## 9. Segunda busca (2026-12-16, tarde): mais bases pediátricas

Pedido do dono: "deve haver mais bancos". Havia. Com os hosts novos (Mendeley via espelho, HF/xet, PhysioNet, Europe PMC/S3) o conjunto pediátrico passou de **35 para 2.693 imagens** com faixa etária, **79 delas de lactentes/neonatos (0-1 a)**. Continua **sem nenhuma máscara de coração de referência abaixo de 4 anos**: tudo o que é novo tem só máscaras de MODELO (nossa, CXAS, CheXmask), para revisão médica.

Colector novo (irmão do anterior, sem alterar `Record`/`PoliteSession`): `backend/medlens_data/collectors/pediatria_rx_extra.py` (`nih-select`, `nih-download`, `nih-build`, `kermany-build`, `epmc-harvest`, `epmc-build`, `combined`, `candidates`). Rodar de `backend/`: `python3 -m medlens_data.collectors.pediatria_rx_extra <cmd>`.

### 9.1 Bases encontradas

| Base | Acesso | Licença | N pediátrico | Idade | Anotações | Situação |
|---|---|---|---|---|---|---|
| **NIH ChestX-ray14** (Wang 2017) | aberto; box.com bloqueado, baixado do espelho HF `iraqigold/nih-chest-xray-14-flat` (arquivo a arquivo) | NIH CC: sem restrição, citar + agradecer | **5.241 imgs / 1.600 pacientes de 1-17 a** (PA 2.671, AP 2.570); 1-4 a: 288 imgs/197 pac. | anos inteiros por imagem | rótulos NLP (ruidosos), 36 caixas NIH (cardiomegalia 9) | **BAIXADO** 1.731 imgs (todas de 1-4 a + 1 por paciente 5-17 a + todas com caixa), 726 MB, `data/datasets/pediatria_rx_nih/` |
| **CheXmask 1.0.0** (Gaggion 2024, PhysioNet) | aberto | CC BY 4.0 | máscaras para as 5.241 imgs pediátricas do NIH | — | pulmão D/E + coração do HybridGNet (**modelo treinado em adultos; não é padrão-ouro**), qualidade RCA | **BAIXADO** só as linhas pediátricas (93 MB), via espelho HF `ming0100/chexmask` (mesmo tamanho de arquivo do PhysioNet; o PhysioNet dava 40 kB/s). Convenção conferida: "Left Lung" = esquerda do paciente (direita da imagem) em 1.731/1.731 |
| **Kermany/Guangzhou** (Cell 2018, Mendeley rscbjbr9sj) | aberto; arquivo do Mendeley atrás de desafio Cloudflare; baixado do espelho HF sem modificação `ahulikal/chest-xray-pneumonia-mirror` | CC BY 4.0 | 5.856 AP (normal/pneumonia bacteriana/viral) | **só da coorte: "1 a 5 anos"**, sem idade por imagem | nenhuma máscara | **BAIXADO** zip 1,2 GB em `raw/`; subconjunto de 818 imgs/803 pacientes (até 150 por classe e split, 1 por paciente) |
| **Figuras Europe PMC** (relatos de caso OA) | aberto (API EBI + bucket S3 do PMC OA) | CC BY / CC BY 4.0 por artigo (registrado por item) | 109 figuras de tórax (79 de 0-1 a, 62 artigos) | da legenda ("7-day-old", "neonate", "infant"); 22 com idade numérica; título do artigo marcado como "só título" | nenhuma | **BAIXADO** (reuso do coletor europepmc_rx + 500 artigos novos), 36 MB. Figuras recortadas/com setas: só revisão/ensino |
| Montgomery + Shenzhen (seção 2) | já no disco | ver acima | 35 | anos | pulmão (+ coração Montgomery) | já usado |
| **VinDr-PCXR / PediCXR** (PhysioNet 1.0.0) | **registro + assinatura do DUA** (Restricted Health Data License 1.5.0; NÃO exige CITI) | restrita | 9.125 estudos, **0 a 10 anos**, hospital pediátrico (Vietnã) | sim (DICOM) | caixas de 36 achados/15 doenças; sem máscara | **é a melhor fonte para 0-1 e 1-5 a**; depende do dono |
| PadChest (BIMCV, Bustos 2020) | formulário BIMCV (bimcv.cipf.es bloqueado aqui) | CC BY-SA 4.0 (conferir na página) | tem grupo de projeção "pediátrico"; N não publicado | ano de nascimento | rótulos de laudo; CheXmask tem máscaras-modelo para o PadChest (4,6 GB) | não baixado; depende do dono |
| CHD-CXR (Front Cardiovasc Med 2024) | Kaggle competition `congenital-heart-disease` (kaggle.com bloqueado; exige login e aceitar regras) | ver página Kaggle (artigo CC BY) | 828 DICOM de crianças: CIA, CIV, PCA, normais | **idade removida** | diagnóstico por eco | não baixado; único com cardiopatia congênita |
| BRAX (PhysioNet) | credenciado + CITI | Credentialed 1.5.0 | majoritariamente adulto (pediatria não verificada) | faixa etária (não verificado) | rótulos | não baixado |
| RSNA Pneumonia / SIIM-ACR / ChestX-Det | Kaggle ou Zenodo 12723762 (10,7 GB) | CC BY 4.0 (espelho) / Kaggle | subconjuntos do NIH (mesmas crianças) | DICOM | caixas / pneumotórax / 13 achados | redundante com NIH; não baixado |
| CheXpert, MIMIC-CXR, VinDr-CXR, JSRT, PAX-Ray++ | vários | — | adultos (JSRT: idade só no CLNDAT do site JSRT, não acessado) | — | — | não servem para pediatria |
| Coleções neonatais (Henderson/Yi/Babyn 777 rx neonatais com cateteres; RSNA RyAI 2020 "100 neonatal radiographs"; Coreia 14.660 neonatais, Jung 2026 doi:10.3389/fped.2026.1673925; 1.491 rx de lactentes para segmentação pulmonar/DBP; Children's National 407+193 com máscara pulmonar) | **não públicas** ou disponibilidade não confirmada (pubs.rsna.org e pmc.ncbi bloqueados aqui) | — | — | — | máscaras pulmonares/cateter | pedir aos autores |
| TB pediátrica: CAPTURE (~11 mil rx de ~20 estudos), Atlas da The Union (<15 a, ensino), TB Portals, Sakha-TB | pedido ao consórcio / site de ensino / DUA / host bloqueado | — | — | — | — | não baixado |
| Zenodo 5732746, 18241127/472/541/637; Mendeley p5rm59k7ph, kpg5yz77gj, 2jg8vfdmpm (RSUA), AugCXR; ieee8023 COVID | abertos | CC BY 4.0 | sem idade/pediatria declarada (ieee8023: 0 com idade < 18) | — | RSUA tem máscara (adulto/COVID) | descartados |
| RSNA Bone Age | aberto | — | mão, não tórax | — | — | só nota |

Contexto da literatura: Hua et al. (medRxiv 2025, PMC12259205) acharam menos de 1-2% de crianças nos dados públicos de imagem; usaram exatamente VinDr-PCXR (0-10 a) como teste pediátrico e NIH/PadChest/CheXpert como adultos. A raridade é real, mas o NIH tem 1.600 crianças com idade e o Guangzhou 5,8 mil pré-escolares.

### 9.2 Conjunto combinado

`data/datasets/pediatria_rx_all/manifest.jsonl` (2.693 linhas; caminhos relativos `../<fonte>/...`; `extra.dataset_dir` diz a pasta). Imagens (pacientes):

| Faixa | Montgomery | Shenzhen | NIH | Kermany | Europe PMC | Total | Coração de referência |
|---|---|---|---|---|---|---|---|
| 0-1 a | 0 | 0 | 0 | ? (coorte 1-5 a pode conter < 12 m) | 79 (62) | **79** | 0 |
| 1-5 a | 1 | 9 | 288 (197) | 818 (803) | 14 (11) | **1.130** | 1 |
| 5-12 a | 8 | 4 | 607 (599) | — | 11 (8) | **630** | 8 |
| 12-18 a | 8 | 5 | 836 (816) | — | 5 (4) | **854** | 8 |

Notas: NIH "1 ano" = 12-23 meses (anos inteiros; limite inferior). Kermany entra em 1-5 a só pela coorte (`age_band_basis`). Europe PMC: idade da legenda; quando só o título do artigo tem a idade, `age_months` fica vazio e `age_basis` avisa ("figura pode ser seguimento posterior").

Extra útil para a pendência P-CLIN-1: `data/datasets/pediatria_rx_nih/chexmask_ctr_by_age.json`, ICT por idade e incidência calculado das máscaras CheXmask (MODELO; 4.855 imagens com RCA >= 0,7; "No Finding"). Mediana: 2-6 a ~0,48-0,52 (PA e AP); 7-13 a PA ~0,46-0,48; 15-17 a PA ~0,43-0,44; AP sistematicamente ~0,03-0,09 acima de PA na mesma idade (P90 chega a 0,60-0,65). Não é referência clínica, mas mostra que um limiar adulto de 0,50 marcaria metade das crianças pequenas normais.

### 9.3 Candidatas para revisão (etapa 3 ampliada)

`python3 -m medlens_data.collectors.pediatria_rx_extra candidates 30,30,10,10` (retomável; amostra fixa `seed=11`, 1 imagem por paciente, alternando fontes; lista em `data/datasets/pediatria_rx_all/sample.json`). Para cada imagem: máscaras do app (`app.rx.analyze_image`, sem alterar código do app) em `data/datasets/<fonte>/candidates/<id>/`, CXAS (venv próprio, `~/medlens-venvs/cxas`, MIT "research use") em `cxas_*.png` **só para 0-1 a** (CPU muito disputado nesta sessão: ~2 min/imagem; 1-5 a ficou sem CXAS), CheXmask quando a imagem é do NIH, e overlay em `data/datasets/<fonte>/overlays/<id>.png` (amarelo/vermelho = app; verde/azul = CXAS; magenta = coração CheXmask). Resultados: `data/datasets/pediatria_rx_all/candidates_results.json`.

**80 linhas novas** anexadas a `docs/research/rx_pediatria_revisao.csv` (agora 115), todas com aviso "candidato - nao e gabarito ate revisao medica (mascara = SAIDA DE MODELO)": 0-1 a 30 (Europe PMC), 1-5 a 30 (10 Europe PMC, 10 Guangzhou, 10 NIH), 5-12 a 10, 12-18 a 10. Com as 35 anteriores, a planilha tem 30 / 40 / 22 / 23 linhas por faixa. 5-12 e 12-18 a ficaram abaixo de 30 por tempo de CPU; elas já têm 8+8 corações de referência e as 1.443 imagens do NIH dessas faixas têm máscara CheXmask para triagem; rodar `candidates 30,30,30,30` completa (as 80 feitas ficam em cache).

**Não há Dice novo:** nenhuma imagem nova tem máscara de referência. O Dice/ICT "oficial" continua só o da seção 4 (Montgomery/Shenzhen, n=35). Abaixo, só concordância **entre modelos** (não é acurácia), para orientar a revisão:

| Faixa | n | app sem pulmões/coração | app usou PSPNet | ICT app (mediana) | ICT CXAS | Dice app x CXAS coração / pulmões | Dice app x CheXmask coração / pulmões |
|---|---|---|---|---|---|---|---|
| 0-1 a | 30 | **14 (47%)** | 10 | 0,42 (n=16) | 0,48 (n=30) | 0,71 / 0,78 (n=16) | — |
| 1-5 a | 30 | 2 | 25 | 0,45 | — | — | 0,60 / 0,79 (n=9, NIH) |
| 5-12 a | 10 | 1 | 8 | 0,48 | — | — | 0,55 / 0,80 (n=5) |
| 12-18 a | 10 | 0 | 9 | 0,40 | — | — | 0,87 / 0,88 (n=6) |

Leitura: em lactentes o pipeline do app **não segmenta metade das imagens** (cai para "campos pulmonares não identificados" ou heurística) e, quando segmenta, os pulmões ficam por dentro dos campos e o coração sai como faixa retangular (ex.: overlay `PMC12976569_FIG1`, RN < 24 h); o CXAS produziu máscara em 30/30 e parece mais plausível no olho, mas também é modelo adulto e precisa da revisão. A concordância app x CheXmask só fica boa (>= 0,87) nos adolescentes. O CheXmask, por sua vez, se marca: RCA média < 0,7 em 94/288 (33%) das imagens de 1-4 a do NIH, contra 39/607 (6%) em 5-11 a e 12/836 (1%) em 12-17 a; exemplo de falha visível: `NIH_00004334_000` (2 a, AP, abdome na imagem, coração do modelo sobre o abdome). Isto reforça a seção 6: ICT pediátrico desligado abaixo de 5 a.

Vazamento: o PSPNet do app (torchxrayvision) foi treinado no ChestX-Det, que é subconjunto do NIH ChestX-ray14. Imagens NIH servem para olhar falhas e para revisão, **nunca como teste** (patch abaixo). Kermany e Europe PMC não estão, que se saiba, no treino do app.

### 9.4 O que depende do dono (passo a passo)

1. **VinDr-PCXR (prioridade 1: única fonte grande de 0-1 a com idade e hospital pediátrico).** Criar conta em physionet.org (Account > Register; confirmar e-mail). Não exige credenciamento nem CITI: abrir https://physionet.org/content/vindr-pcxr/1.0.0/, rolar até "Files", clicar em "sign the data use agreement" (PhysioNet Restricted Health Data Use Agreement 1.5.0) e aceitar. Depois, duas opções: (a) baixar em outro computador com `wget -r -N -c -np --user SEU_USUARIO --ask-password https://physionet.org/files/vindr-pcxr/1.0.0/` e copiar para `data/datasets/vindr_pcxr/raw/`; ou (b) numa sessão, eu peço a credencial pelo formulário seguro (`request_credential`, host physionet.org, tipo usuário/senha) e baixo só uma amostra estratificada por idade (DICOM `PatientAge`). Não colar senha no chat. O DUA proíbe redistribuir: fica só local.
2. **Kaggle (CHD-CXR, cardiopatia congênita, 828 crianças).** Exige: liberar `www.kaggle.com` e `storage.googleapis.com/kaggle-*` na rede da sessão, ter conta Kaggle, abrir https://www.kaggle.com/competitions/congenital-heart-disease e clicar "Join/I understand and accept" nas regras; gerar token em Settings > API. Na sessão eu peço o token por `request_credential` (nunca no chat). Idade foi removida pelos autores: serve para ICT em cardiopatia, não para faixa etária.
3. **PadChest.** Preencher o formulário em bimcv.cipf.es (projeto PadChest), aceitar os termos e baixar o CSV de metadados + as partes de imagem que contêm crianças (o CSV traz ano de nascimento e o grupo de projeção "pediátrico"); liberar o host de download que o BIMCV indicar. Máscaras-modelo do CheXmask para o PadChest já são abertas (4,6 GB, posso filtrar só as crianças como fiz com o NIH).
4. **Revisar** as linhas novas da planilha `docs/research/rx_pediatria_revisao.csv` (marcadas "candidato - nao e gabarito ate revisao medica"), começando por 0-1 a e 1-5 a. Sem isso nenhuma faixa < 5 a tem coração de referência.
5. **Aplicar ou rejeitar** `docs/planning/patches/pediatria_extra_splits.patch` (substitui `pediatria_splits.patch`: inclui a entrada pediatria_rx e as 3 novas; `git apply --check` passa). Ponto principal: NIH fica **só dev** porque o PSPNet do app foi treinado no ChestX-Det (subconjunto do NIH) — usar NIH como teste seria vazamento.
6. Opcional: pedir aos autores os conjuntos neonatais não públicos (Henderson/Yi/Babyn, Saskatchewan; Jung et al. 2026, Korea University) e o CAPTURE (TB pediátrica).

### 9.5 Bloqueios de rede desta sessão

Bloqueados ou inutilizáveis: kaggle.com, nihcc.app.box.com, bimcv.cipf.es, imaging.cs.msu.ru (Sakha-TB), pubs.rsna.org, pmc.ncbi.nlm.nih.gov (texto lido via Europe PMC), export.arxiv.org; data.mendeley.com responde à API mas o download do arquivo cai em desafio Cloudflare e o cache S3 (prod-dcd-datasets-cache-zipfiles) dá 403; data.lhncbc.nlm.nih.gov 403; storage.googleapis.com do NIH (bucket de saúde do Google) 403; PhysioNet aberto funciona, mas a 40 kB/s para arquivos grandes (CheXmask veio do espelho HF). Zenodo: a API funciona (máx. 25 por página); a busca web do Zenodo dá 403 por "tráfego incomum".
