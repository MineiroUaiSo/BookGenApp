# RX pediátrico: conjunto de validação da segmentação (pulmões, coração) e do ICT

Data: 2026-12-16. Uso pessoal e ensino (licenças não comerciais aceitas, registradas por item). Pendência de origem: RETOMADA.md, "(F1) ICT pediátrico exige segmentação ONNX". Hoje o modo pediátrico do app não emite ICT; este documento define como medir se a segmentação frontal já serve em crianças antes de liberar.

**Resumo honesto:** não achei, com o acesso desta sessão, nenhum conjunto aberto de RX pediátrico com máscara de coração e idade. O que existe de verdade é o subconjunto de crianças (< 18 anos) de Montgomery e Shenzhen, que já estavam no disco: **35 imagens frontais (PA), 17 com máscara de coração de referência (Montgomery) e 35 com máscara de pulmão de referência**. Zero lactentes (< 12 meses) e só 10 crianças de 1 a 5 anos. É um conjunto pequeno, útil para um primeiro corte e para achar modos de falha, não para liberar o recurso sozinho (critérios na seção 6).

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

Campos por registro (`Record.extra`): `age_months` (anos inteiros x 12 = limite inferior; "16mo" = 16), `age_years_completed`, `age_band`, `sex`, `patient_id`, `masks` (caminhos; chaves `left_lung`/`right_lung`/`heart` pelo lado do PACIENTE, direita do paciente = esquerda da imagem; Shenzhen só `lungs`), `mask_origin`, `masks_are_ground_truth`, `origin_source`, `origin_split`, `split_proposed`, `orientation`. Verificação de orientação: o centroide horizontal do coração fica à direita da imagem em 35/35 imagens (esperado em PA sem dextrocardia). Atribuição e licença por item vêm dos manifests de origem (Montgomery: não redistribuir fora do grupo de pesquisa).

Contagem (imagens; < 18 anos; todas PA/frontal, normal ou TB):

| Faixa | Montgomery (pulmão+coração) | Shenzhen (só pulmão) | Total |
|---|---|---|---|
| 0 a 1 a (< 12 m) | 0 | 0 | **0** |
| 1 a 5 a | 1 | 9 | 10 |
| 5 a 12 a | 8 | 4 | 12 |
| 12 a 18 a | 8 | 5 | 13 |
| **Total** | **17** | **18** | **35** (33 pacientes) |

Por rótulo: 27 normais, 8 TB. Montgomery 0264/0313/0316 (M, 15-16 a, mesma lesão LSE) tratados como um paciente. Excluídos os de 18 anos completos (fora da faixa 0..215 meses do app).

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

Modo de falha visível (Shenzhen, lactentes e pré-escolares): o pulmão previsto invade o mediastino superior (timo) e o coração candidato fica largo/baixo (exemplo `CHNCXR_0075_0`, 1 ano). Dice de pulmão 0,64 a 0,73 em vários de 1 a 3 anos. Em AP de lactente o ICT pelo método atual não é confiável: não há coração de referência abaixo de 4 anos para provar o contrário.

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
- Lado dos pulmões do Shenzhen não é confiável (imagens espelhadas); só a união foi usada.
- Máscaras de coração Brioso 2023 são referência publicada, não revisadas por nós; vale a mesma auditoria visual no overlay.
