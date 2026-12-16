# ICT (índice cardiotorácico) e a "faixa cinzenta" em torno de 0,50 — revisão e recomendação para o MedLens

Uso: educacional / pessoal. Não é dispositivo médico. Data da revisão: 2026-12-16.
Método: PubMed (via MCP) + buscas web; resumos lidos, texto completo não. `[NV]` = não verificado em fonte primária (citado por fonte secundária, memória de livro-texto ou inferência minha). Todo número de PubMed abaixo vem do resumo indexado.

Limitação desta revisão: `pmc.ncbi.nlm.nih.gov` e `cmaj.ca` não resolveram na rede da sessão, então não li textos completos nem a revisão sistemática de 2025 citada por buscador (ver `[NV]` na seção 1).

## 1. Resumo da evidência

### 1.1 Origem do corte 0,50
- Danzer C. The cardiothoracic ratio: an index of cardiac enlargement. Am J Med Sci 1919;157:513-554. Propôs a razão diâmetro transverso do coração / diâmetro interno do tórax em filme a ~1,8 m. Fontes secundárias dizem que recomendou inspiração média e considerou >50% suspeito. `[NV]` — não acessei o original; o detalhe "recrutas militares" aparece em um só resultado de busca e não confirmei.
- O 0,50 é um corte histórico de convenção (limite superior "da população geral"), não derivado de curva ROC contra padrão-ouro moderno. Série ganesa de 1989 adultos em PA: média 0,459 (F 0,467; M 0,452), e ICT cresce com a idade (Mensah 2015, PMID 26693191).

### 1.2 Acurácia diagnóstica (ICT > 0,50, PA, vs ecocardiograma/ventriculografia)
Padrão consistente: **especificidade alta, sensibilidade baixa a moderada** — o ICT "normal" não exclui cardiopatia.

| Estudo | Referência | Resultado |
|---|---|---|
| Khan 2023, J Pak Med Assoc, doi:10.47391/JPMA.6089 (PMID 36800715), n=79 | eco | sens 54,4%, esp 90,9%, acurácia 69,6% |
| Biharas Monfared 2015, Iran Red Crescent Med J, doi:10.5812/ircmj.18242 (PMID 25763274), n=197 | eco | sens 34%, esp 84,5% |
| Ribeiro 2012, Arq Bras Cardiol, doi:10.1590/s0066-782x2012005000073 (PMID 22858617), n=177 hipertensos | eco, HVE | ICT sens 17% para HVE; frontal+perfil 52%; +ECG 54% |
| Jung 1995, Rofo, doi:10.1055/s-2007-1015902 (PMID 7772757), n=193 | ventriculografia | ICT sens 77,3%/57,4%, esp 79,3%/80,8% (volume diastólico / FE) |
| Chana 2015, J R Soc Med, doi:10.1177/0141076815588314 (PMID 26152673), n=272 | eco, disfunção VE/VD | melhor corte em PA **>0,55**: sens 62,5%, esp 76,5%, RV+ 2,56, VPP 29,5%; AP não preditivo |
| Chang 2022, Int J Cardiovasc Imaging, doi:10.1007/s10554-021-02465-z (PMID 34966961), n=173 | eco, diâmetro VE indexado | **sem correlação** ICT×DDVE (r=0,011); ICT não prediz dilatação VE |
| Gollub 2012, J Comput Assist Tomogr, doi:10.1097/RCT.0b013e318241e585 (PMID 22261772), n=101 | eco, HVE | ICT-TC AUC 0,70 (IC95% 0,51-0,90); ICT <0,49 sugere baixa probabilidade de HVE (estudo pequeno) |
| Jotterand 2020, Int J Legal Med, doi:10.1007/s00414-019-02113-1 (PMID 31346689), TC post-mortem | peso do coração | AUC 0,77 só ICT; 0,88 com idade, sexo e IMC |

Leitura: o ICT mede a silhueta (inclui derrame pericárdico, gordura epicárdica, aorta, posição do coração), não câmaras. Como "sinal de triagem de silhueta aumentada" é razoável; como diagnóstico de cardiopatia ou de dilatação específica é fraco. Isto sustenta a redação do MedLens "sugere aumento da silhueta" e jamais "coração normal" quando ICT <0,50.

### 1.3 Outros cortes propostos
- 0,55 em PA (Chana 2015, acima); 0,60 em AP (Sahin 2019, abaixo); <0,49 para baixa probabilidade de HVE (Gollub 2012); faixa 0,42-0,55 aparece na literatura de populações específicas — não localizei estudo único que sustente exatamente 0,42-0,55 `[NV]`. Resumo secundário (CMAJ 2016, "0,5 tem baixa especificidade") não verificado `[NV]`.

### 1.4 Variabilidade de medida e ICT automático
- Manual, grande série: coeficiente de variação interobservador 2,13% (≈0,010 em ICT 0,50) (Saiviroonporn 2022, BMC Med Imaging, doi:10.1186/s12880-022-00767-9, PMID 35296262, n=7517 validação / 9386 teste). Critério de "resultado excelente" deles: variação dentro de ±1,8% da faixa humana (≈±0,01); modelos combinados CV 1,36-1,55%.
- Yoshida 2023, Quant Imaging Med Surg, doi:10.21037/qims-23-187 (PMID 37869343): U-Net vs 4 radiologistas, ICC 0,91-0,93 (modelo avançado), 0,77-0,82 (inicial); média do ICT do modelo 51,0% vs 49,8% manual — **viés sistemático de ~+0,01 a +0,02 entre modelos** (aqui superestimou; no MedLens o viés relatado é de subestimação).
- Feng 2025, Med Biol Eng Comput, doi:10.1007/s11517-024-03263-0 (PMID 39708230): conjunto de segmentação, r=0,98; AUC 0,988 para aumento, sens 79,5%, esp 99,1%.
- Lee 2021, Sci Rep, doi:10.1038/s41598-021-96433-1 (PMID 34413405): n=1000 PA; desempenho cai quando lesões obscurecem as bordas cardíacas; autores concluem que detecção totalmente automática "sem intervenção humana" foi limitada.
- Erros de ±0,02-0,03 do ICT automático (enunciado do pedido): consistente com CV humano 2% + erro de segmentação, mas não localizei um estudo único que reporte exatamente MAE 0,02-0,03 `[NV]`.

### 1.5 AP/portátil vs PA
- Sahin 2019, Int J Cardiovasc Imaging, doi:10.1007/s10554-018-1442-x (PMID 30143921), n=200 (130 com eco): ICT em AP **0,075 maior** que na TC axial/escout (coração +~3 cm; tórax +~2 cm). Corte 0,50 em AP: sens 86%, esp 32%; 0,55: 61%/66%; 0,60: 34%/92%. Conclusão dos autores: **0,60 é mais apropriado que 0,50-0,55 em AP**.
- Chon 2011, J Korean Med Sci, doi:10.3346/jkms.2011.26.11.1446 (PMID 22065900): diâmetro cardíaco PA/AP = 0,00099 × distância(cm) + 0,79 (a 100 cm ≈ 0,89; a 180 cm ≈ 0,97). Magnificação do coração depende da distância foco-filme; ICT corrigido a partir de PA prévio, sens 61%, esp 54%.
- Chana 2015: em AP o ICT não prediz disfunção ventricular.
- Decúbito/supino, inspiração fraca e rotação elevam o ICT adicionalmente (textos: Felson, Fraser & Paré, Brant & Helms — já em `knowledge/references.yaml`; não revisei as páginas desta vez) `[NV]`.

### 1.6 Inspiração, rotação, biotipo, idade, sexo, obesidade, perfil
- Inspiração: Danzer recomendou inspiração média (secundário `[NV]`); inspiração rasa alarga a silhueta (livros-texto) `[NV]` como valor numérico. Em neonatos, a contagem de costelas posteriores prediz melhor o ICT que a anterior; faixa inspiratória normal 6,6-9,4 costelas posteriores (Edwards 1981, abaixo).
- Idade: ICT cresce com a idade (Mensah 2015, PMID 26693191); "Effect of Aging on the Cardiothoracic Ratio of Men" (Scilit, citação secundária) `[NV]`. Idosos: aorta alongada/ectasia e cifose alargam a silhueta sem aumento cardíaco `[NV]`.
- Sexo: mulheres com ICT médio ligeiramente maior (0,467 vs 0,452; Mensah 2015). No modelo post-mortem, idade, sexo e IMC melhoram AUC de 0,77 para 0,88 (Jotterand 2020).
- Obesidade: elevação diafragmática e gordura epicárdica/pericárdica aumentam a silhueta; correlação IMC×ICT e CTR×tortuosidade aórtica reportadas (Mochida 2006, Angiology, doi:10.1177/000331970605700112, PMID 16444461 — correlação, não corte). Sem estudo de corte ajustado por IMC verificado.
- Perfil (retroesternal/retrocardíaco, sinal de Hoffman-Rigler): PubMed não retornou nada para "Hoffman-Rigler"; só tenho Ribeiro 2012 (frontal+perfil elevou a sensibilidade para HVE de 17% para 52%). Sinais de perfil: `[NV]` como evidência primária; manter como "complemento a conferir", sem limiar numérico.

### 1.7 Pediatria
- Edwards DK, Higgins CB, Gilpin EA. The cardiothoracic ratio in newborn infants. AJR 1981;136:907-913. doi:10.2214/ajr.136.5.907 (PMID 6784525): 175 RN normais ≤1 semana, AP supino; faixa normal **43,2%-56,5%** (largura interna da oitava costela) ou 42,7%-56,4% (largura interna máxima); **≥57% considerado aumentado**. Ventilação assistida não alterou significativamente.
- Odita 1987, Clin Radiol, doi:10.1016/s0009-9260(87)80029-6 (PMID 3568553): RN nigerianos normais, ICT médio 49,1% (menor que em caucasianos); SDR 51,2%, asfixia 50,8%. Variação por população.
- Wozniak 2006, J Perinatol, doi:10.1038/sj.jp.7211605 (PMID 17024141): MBPN, AP supino 1º dia; ICT médio 0,479 (AIG) vs 0,523 (PIG). Prematuros PIG: padrões "normais" não servem.
- Livros-texto/secundário: neonato <0,60; lactente <0,55; criança >~0,50 como aumento `[NV]` (resultado de busca web, sem fonte primária); o timo (vela, onda) é normal em lactentes e some entre ~2-8 anos e pode alargar o mediastino/ICT aparente. Fontes pediátricas primárias (Caffey) não consultadas `[NV]`.
- Não localizei tabela pediátrica de ICT por faixa etária em PubMed além dos neonatos acima (a busca de "reference values children" retornou zero). Para o MedLens, **pediatria permanece pendente de revisão médica (P-CLIN-1)**.

### 1.8 Diretrizes e livros
- Fleischner Society glossary: define "cardiomegalia" como aumento do tamanho cardíaco; não fixa ICT numérico `[NV]` (consta no repositório como `fleischner_glossary`).
- Felson (ed. 2025) e Brant & Helms usam ICT >0,50 em PA adulto, com ressalva de AP, inspiração e idade `[NV]` (consta em `references.yaml`).
- Não localizei posição específica da ESC, ACR ou CBR (Colégio Brasileiro de Radiologia) fixando corte de ICT nem faixa limítrofe `[NV]`.
- Evidência de banda indeterminada em relato automático: não encontrei guia que a prescreva para ICT. O argumento é metrológico: as publicações acima mostram CV humano de ~2% (≈0,01), ICC modelo×humano 0,91-0,93 e viés entre modelos de ~0,01-0,02; **dicotomizar em 0,50 transforma esse ruído em "normal" vs "alterado"**. Com sens 34-55% e esp 85-91% (ICT>0,50 isolado), qualquer valor perto de 0,50 informa pouco. É inferência de engenharia, não recomendação de sociedade.

## 2. Tabela de limiares por projeção e população (evidência)

| Projeção / população | Corte citado | Força da evidência | Fonte |
|---|---|---|---|
| Adulto PA, inspiração adequada | >0,50 sugere aumento | Convenção histórica; precisão moderada (esp alta, sens baixa); **moderada** | Danzer `[NV]`; Khan; Biharas; Jung |
| Adulto PA, melhor corte para disfunção VE/VD | >0,55 | Fraca-moderada, 1 estudo | Chana 2015 |
| Adulto PA, exclusão de HVE | <0,49 | Fraca, n pequeno | Gollub 2012 |
| Adulto AP/portátil | 0,60 (esp 92%) | Fraca-moderada, 1 estudo | Sahin 2019 |
| Adulto AP, magnificação | ICT-AP ≈ ICT-PA + 0,075 | Fraca-moderada | Sahin 2019; Chon 2011 |
| Neonato AP supino | normal 0,43-0,56; ≥0,57 aumentado | Moderada (n=175) | Edwards 1981 |
| Neonato nigeriano normal | média 0,49 | Fraca (populacional) | Odita 1987 |
| MBPN AIG/PIG | médias 0,48/0,52 | Fraca | Wozniak 2006 |
| Lactente | <0,55 | **NV** | livros-texto |
| Criança | <0,50 | **NV** | livros-texto |

## 3. Recomendação para o MedLens

### 3.1 Decisão sobre a faixa 0,47-0,53
Justificada, mas **mínima**. Raciocínio:
- ruído humano ≈ ±0,01 (CV 2%); ruído do nosso modelo (MAE ≈ 0,025 vs máscaras de especialista) ≈ 2,5× maior;
- se o erro for ~gaussiano (a verificar com Bland-Altman no nosso conjunto de validação `[NV]`), MAE 0,025 ⇒ DP ≈ 0,031 ⇒ intervalo de ~90% ≈ ±0,05;
- portanto ±0,03 (0,47-0,53) cobre só ~1 MAE (~60-65% dos casos); **±0,05 (0,45-0,55)** cobre ~90% e coincide com a incerteza já declarada no código (`ICT_INCERTEZA_VALOR = 0.05`).

Regra proposta: `semi-largura = max(0,03; 1,64 × 1,25 × MAE_validado)`. Com MAE 0,025 ⇒ **0,05** para ICT de modelo; 0,03 para ICT confirmado manualmente pelo usuário (se um dia houver edição). A faixa 0,47-0,53 fica como a faixa para "boa qualidade e conferido". Para o app atual (só modelo), usar 0,45-0,55.

Observação: a máscara do modelo "tende a subestimar" o coração (nota H1). Se o viés for mesmo negativo, deslocar a faixa para cima não ajuda; por isso o texto de limite inferior **nunca** deve dizer "coração normal".

### 3.2 Bandas (ICT de modelo, qualidade técnica adequada)

| Grupo | Esperado | Limítrofe | Aumentado (provável) |
|---|---|---|---|
| Adulto PA (≥18 a) | <0,45 | 0,45-0,55 | >0,55 |
| Adulto AP/portátil/decúbito | <0,50 | 0,50-0,60 | >0,60 |
| Recém-nascido (0-28 d), AP | <0,55 | 0,55-0,62 | >0,62 |
| Lactente (1-12 m) | <0,55 | 0,55-0,60 | >0,60 |
| Criança 1-8 a | <0,50 | 0,50-0,55 | >0,55 |
| >8 a / adolescente | usar bandas de adulto PA | — | — |

Justificativa de cada banda:
- Adulto PA: corte 0,50 ±0,05; limite superior 0,55 coincide com Chana (melhor corte PA).
- Adulto AP: corte clássico + 0,075 de magnificação e corte de esp 92% em 0,60 (Sahin); região 0,50-0,60 não deve ser chamada de normal nem de aumentada.
- Neonato: Edwards (≥0,57 aumentado) ± incerteza ⇒ 0,55-0,62; AP supino é a regra no recém-nascido, então não há outra projeção.
- Lactente/criança: valores de livro-texto `[NV]` ± 0,05 (centro 0,55 e 0,50). **Precisam de validação médica** (P-CLIN-1) antes de ativar; hoje o app bloqueia ICT pediátrico e deve continuar bloqueando.
- Em ≥ 18 anos o RX do MedLens já só aceita 0..215 meses (pediatria); as linhas "adulto" são para o dia em que o RX adulto for habilitado, ou para o modo geral.

### 3.3 Redação exata (pt-BR)

Esperado (adulto PA):
> "Índice cardiotorácico estimado de {v} (PA), abaixo da faixa de atenção. Este achado, isolado, não exclui cardiopatia e não substitui avaliação clínica."

Limítrofe (adulto PA):
> "Índice cardiotorácico estimado de {v} (PA), na faixa limítrofe (0,45-0,55). A estimativa automática tem incerteza de cerca de ±0,05, então esse valor não permite afirmar nem excluir aumento da silhueta cardíaca. Conferir manualmente e, se houver dúvida, correlacionar com perfil e clínica."

Aumentado (adulto PA):
> "Índice cardiotorácico estimado de {v} (PA), acima de 0,55. Sugere aumento da silhueta cardíaca; a silhueta inclui coração e pericárdio, e não identifica a câmara aumentada. Correlacionar clinicamente."

AP:
> "Incidência AP/portátil: o coração aparece ampliado (magnificação de cerca de 0,05-0,08 no ICT). ICT estimado de {v}; o corte de 0,50 de PA não vale aqui. Interpretar como {limítrofe|sugestivo de aumento se >0,60}; confirmar em PA/perfil."

Pediátrico (quando ativado):
> "ICT estimado de {v} para {faixa etária}. O limite normal varia com a idade (maior em recém-nascidos e lactentes) e o timo pode alargar a silhueta. Valores de referência pediátricos pendentes de validação por médico; use apenas como apoio de estudo."

Palavras proibidas: "normal" (exceto "abaixo da faixa de atenção"), "diagnóstico de cardiomegalia", "exclui". Severidade no código: esperado → sem achado (já é o caso), limítrofe → `borderline`, aumentado → `abnormal` só em PA com qualidade adequada; em AP no máximo `borderline`.

### 3.4 Condições em que o ICT é não confiável (rebaixar para "não avaliável" ou forçar limítrofe)
1. AP, portátil ou decúbito (magnificação ~+0,075; Sahin 2019; Chon 2011) — nunca "aumentado" por 0,50; mostrar a banda AP.
2. Inspiração insuficiente (menos de ~8-9 arcos costais posteriores visíveis em adulto; neonato 6,6-9,4 posteriores, Edwards 1981) — o app já estima qualidade técnica, usar esse critério `[NV: o limiar adulto veio de livro-texto]`.
3. Rotação importante (clavículas assimétricas / coluna fora do centro) — altera diâmetros; sem estudo numérico verificado `[NV]`.
4. Timo volumoso (lactente/criança pequena) e pectus excavatum (desloca coração, alarga silhueta).
5. Bordas cardíacas obscurecidas (derrame, consolidação, atelectasia): a segmentação perde desempenho (Lee 2021).
6. Obesidade, gravidez, ascite (elevação diafragmática) e idosos com aorta ectásica/cifose — alargam a silhueta sem cardiomegalia `[NV]`.
7. Segmentação heurística (sem modelo) — já proibida pelo código (R7).

### 3.5 Como a incerteza do modelo alarga a faixa
- ICT_banda_inferior = corte − h; ICT_banda_superior = corte + h, com `h = max(0,03; 2,05 × MAE_validado)`; com MAE 0,025, h ≈ 0,05. Reavaliar h sempre que o modelo mudar (fonte: validação do projeto, não da literatura).
- Se qualquer condição da seção 3.4 estiver presente, somar 0,02 a h (alargamento adicional por pior segmentação, valor heurístico `[NV]`) ou forçar "limítrofe/não avaliável".
- Mostrar no laudo o intervalo, por exemplo "ICT 0,52 (0,47-0,57)", em vez de só o ponto.
- Medir o MAE por subgrupo (PA/AP, com/sem derrame, pediátrico) antes de ligar pediatria; é provável que o MAE de 0,025 não seja uniforme.

## 4. Lacunas
- Danzer 1919 original, Caffey, Fleischner (definição literal), ESC/ACR/CBR: não verificados.
- Nenhuma tabela pediátrica de ICT por idade (1 mês a 18 anos) encontrada em PubMed.
- Sinais de perfil (Hoffman-Rigler, retroesternal): sem fonte primária localizada.
- Efeito de rotação/inspiração em unidades de ICT: sem número verificado.
- Gaussianidade do erro do nosso modelo: a medir.

## 5. Referências (citação completa)
1. Danzer C. The cardiothoracic ratio: an index of cardiac enlargement. Am J Med Sci. 1919;157:513-554. `[NV]`
2. Edwards DK, Higgins CB, Gilpin EA. The cardiothoracic ratio in newborn infants. AJR Am J Roentgenol. 1981;136(5):907-913. doi:10.2214/ajr.136.5.907. PMID 6784525.
3. Sahin H, et al. Is there any diagnostic value of anteroposterior chest radiography in predicting cardiac chamber enlargement? Int J Cardiovasc Imaging. 2019 Jan. doi:10.1007/s10554-018-1442-x. PMID 30143921.
4. Chana HS, Martin CA, Cakebread HE, Adjei FD, Gajendragadkar PR. Diagnostic accuracy of cardiothoracic ratio on admission chest radiography to detect left or right ventricular systolic dysfunction. J R Soc Med. 2015;108(8):317-324. doi:10.1177/0141076815588314. PMID 26152673.
5. Saiviroonporn P, et al. A clinical evaluation study of cardiothoracic ratio measurement using artificial intelligence. BMC Med Imaging. 2022 Mar 16. doi:10.1186/s12880-022-00767-9. PMID 35296262.
6. Yoshida K, et al. Deep learning-based cardiothoracic ratio measurement on chest radiograph: accuracy improvement without self-annotation. Quant Imaging Med Surg. 2023 Oct. doi:10.21037/qims-23-187. PMID 37869343.
7. Chon SB, Oh WS, Cho JH, Kim SS, Lee SJ. Calculation of the cardiothoracic ratio from portable anteroposterior chest radiography. J Korean Med Sci. 2011;26(11):1446-1453. doi:10.3346/jkms.2011.26.11.1446. PMID 22065900.
8. Chang S, et al. Relationship between enlarged cardiac silhouette on chest X-ray and left ventricular size on transthoracic echocardiography. Int J Cardiovasc Imaging. 2022 Apr. doi:10.1007/s10554-021-02465-z. PMID 34966961.
9. Khan J, et al. A morphological study comparing heart size measurement on chest radiograph with echocardiography in local population. J Pak Med Assoc. 2023 Feb. doi:10.47391/JPMA.6089. PMID 36800715.
10. Biharas Monfared A, et al. Comparison of radiological findings of chest x-ray with echocardiography in determination of the heart size. Iran Red Crescent Med J. 2015. doi:10.5812/ircmj.18242. PMID 25763274.
11. Ribeiro AB, et al. Accuracy of chest radiography plus electrocardiogram in diagnosis of hypertrophy in hypertension. Arq Bras Cardiol. 2012 Sep. doi:10.1590/s0066-782x2012005000073. PMID 22858617.
12. Gollub MJ, et al. Shall we report cardiomegaly at routine computed tomography of the chest? J Comput Assist Tomogr. 2012 Jan-Feb. doi:10.1097/RCT.0b013e318241e585. PMID 22261772.
13. Jung P, et al. Value of thoracic radiography in the assessment of cardiac size. Rofo. 1995 May. doi:10.1055/s-2007-1015902. PMID 7772757.
14. Jotterand M, Faouzi M, Dédouit F, Michaud K. New formula for cardiothoracic ratio for the diagnosis of cardiomegaly on post-mortem CT. Int J Legal Med. 2020;134(2):663-667. doi:10.1007/s00414-019-02113-1. PMID 31346689.
15. Feng et al. Automated measurement of cardiothoracic ratio based on semantic segmentation integration model using deep learning. Med Biol Eng Comput. 2025 May. doi:10.1007/s11517-024-03263-0. PMID 39708230.
16. Lee et al. Evaluation of the feasibility of explainable computer-aided detection of cardiomegaly on chest radiographs using deep learning. Sci Rep. 2021;11:16885 `[NV número do artigo]`. doi:10.1038/s41598-021-96433-1. PMID 34413405.
17. Mensah YB, et al. Establishing the cardiothoracic ratio using chest radiographs in an indigenous Ghanaian population. Ghana Med J. 2015;49(3). doi:10.4314/gmj.v49i3.6. PMID 26693191. `[NV primeiro autor — conferir]`
18. Odita JC, Okolo AA, Omene JA. Cardiothoracic ratio in Nigerian newborn infants. Clin Radiol. 1987;38(2):187-189. doi:10.1016/s0009-9260(87)80029-6. PMID 3568553.
19. Wozniak LJ, Hussain SA, Goldman H, Hand IL. The cardiothoracic ratio in AGA and SGA very low birth weight newborn infants. J Perinatol. 2006;26(12):769-771. doi:10.1038/sj.jp.7211605. PMID 17024141.
20. Mochida M, et al. Visceral fat obesity contributes to the tortuosity of the thoracic aorta on chest radiograph in poststroke Japanese patients. Angiology. 2006;57(1):85-91. doi:10.1177/000331970605700112. PMID 16444461.

Nota: nesta lista o primeiro autor de Mensah (26693191), Khan, Sahin e Chana foi lido dos metadados; Mensah, Feng e Yoshida aparecem apenas com o sobrenome retornado pela ferramenta — conferir iniciais antes de publicar.
