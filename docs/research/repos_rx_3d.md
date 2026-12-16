# Varredura de repositórios e modelos para 3D de tórax a partir de PA + perfil (MedLens, ensino/uso pessoal)

Data: 2026-12-16. Escopo: só RX (ECG fora). Complementa `docs/research/repos_rx.md` (X2CT-GAN, PerX2CT, X2BR/Saurabh-66,
SAX-NeRF, DiffDRR, TotalSegmentator, CXAS e MedSAM **não foram reavaliados**; só aprofundados onde útil).
Uso declarado: pessoal e ensino, sem fins comerciais. Isso muda o peso das licenças NC e SA, mas elas continuam
registradas por item. Nada foi commitado; nenhum arquivo compartilhado foi alterado.

## Método e limites

- Busca com `gh api search/repositories` (funcionou nesta sessão; estrelas e datas abaixo vêm dela), PubMed e busca
  web. A leitura de repositório externo exige `add_repo`: só o **BodyParts3D** foi clonado (leitura, nada executado) em
  `scratchpad/scout_3d/bodyparts3d`. Os demais foram avaliados por metadados da busca (licença declarada, data do
  último push) e **não** foram abertos: marcados **[M]**.
- Não achei, em nenhuma fonte, um método aprendido aberto, permissivo e validado que reconstrua tórax inteiro (pulmões,
  coração, vasos, costelas) a partir de PA+perfil reais. Os métodos publicados são para osso isolado (fêmur, coluna,
  joelho) ou para TC (X2CT).
- Pediatria: **não existe** malha/atlas pediátrico torácico aberto e pronto. Há dados para construir um (abaixo).

## Tabela ranqueada

| # | Item | Para quê | Licença | Pesos/dados | CPU | Veredito |
|---|---|---|---|---|---|---|
| 1 | **BodyParts3D** (Kevin-Mattheus-Moerman/BodyParts3D, 208 estrelas, push 2026-12-07; dado original Life Science DB Center) | template de pulmões (lobos), coração, traqueia, aorta, 24 costelas + cartilagens, 22 vértebras, esterno, clavículas, escápulas, esôfago, cava | repo MIT; **dado CC BY-SA 2.1 JP** (atribuição + compartilha-igual) [V, `LICENSE_content`] | 934 STL em mm, macho adulto único, 1,8 GB com PNGs | sim | **Adotado no protótipo** (item 1 deste doc). Compatível com ensino; obra derivada (npz) herda CC BY-SA |
| 2 | Z-Anatomy (LluisV/Z-Anatomy, 428 estrelas) | atlas mais completo, baseado em BodyParts3D, com sexo feminino e músculos | **CC BY-SA 4.0** (conteúdo e app) [busca web] | .blend grande | sim | Alternativa/fonte futura (corpo feminino); não necessário agora |
| 3 | ashemag/human-atlas, slorksmo/Human-Atlas (MIT, 4,7 mil e 21 estrelas) | visualizador web com BodyParts3D (e corpo feminino HRA) | MIT no código; dados herdam CC BY-SA / CC BY | malhas glTF | sim | Referência de UX para o visualizador 3D; não é método de reconstrução |
| 4 | HRA / NIH 3D organs (embryogenesis/hra-2022-reproductive-reference-organs, CC BY 4.0) | órgãos de referência | CC BY 4.0 | glb | sim | Só pélvico nessa coleção; tórax do HRA exige download oficial [M] |
| 5 | **Jolivet 2010**, Med Biol Eng Comput ([DOI](https://doi.org/10.1007/s11517-010-0610-5)) | costelas por biplanar: deformar objeto pré-personalizado; erro vs TC 1,3 a 6,3% nos parâmetros | artigo | — | sim | **Base conceitual do protótipo** |
| 6 | Dworzak 2010, Int J CARS (reconstrução de caixa torácica por SSM a partir de 2D) | SSM de costelas ajustado a PA+perfil binários, erro 2,2 a 4,7 mm | artigo [busca web] | código não público | sim | Referência para o passo seguinte (SSM em vez de 1 template) |
| 7 | Weaver 2014, J Anat ([DOI](https://doi.org/10.1111/joa.12203)) | funções de idade e sexo para forma de costelas (0 a 100 anos) | artigo | CT de 339 pessoas | — | **Único insumo pediátrico concreto** para escalar o template por idade (sem malhas) |
| 8 | SdAOF (xmed-lab, MIT, push 2025-04) [M] | campo de ocupação para osso (fêmur) a partir de biplanar | MIT | treinar | GPU | Ideia: nada para tórax; só osso longo |
| 9 | PPCNet (IGRS-Imaging, MIT, 3 estrelas) [M] | vértebras por nuvem de pontos condicionada a biplanar | MIT | n/d | n/d | Relevante só se um dia houver coluna 3D individual |
| 10 | RadGS_Reg, X-Field (Apache-2.0), X-Gaussian (sem licença), Xrays_CT (sem licença) [M] | Gaussian/NeRF e CT a partir de poucas projeções | variadas | por caso | GPU | Pular: precisam de dezenas de projeções calibradas ou treino em GPU (mesma conclusão do SAX-NeRF) |
| 11 | UK-Digital-Heart-Project/Statistical-Shape-Model (60 estrelas), respiratorySSAMpy (4), lung_modelling (GPL-3) [M] | SSM de coração, pulmões e lobos | n/d, n/d, GPL-3 | dados de TC de terceiros | sim | Só ideia: SSM de pulmão/coração exige coorte de TC; fora do alcance agora |
| 12 | raheemthebo/2D-X-ray-to-3D-Bone-Reconstruction, Jeevan-Neupane/biplanar-bone-reconstruction (sem licença) [M] | redes biplanar para osso | nenhuma | n/d | n/d | Pular (sem licença, sem validação) |
| 13 | **Pediatric-CT-SEG** (TCIA, 359 TCs de 5 dias a 16 anos, contornos de órgãos) | construir template/atlas pediátrico por faixa etária com TotalSegmentator/contornos | TCIA (CC BY 4.0 [M], conferir) | download TCIA | sim | **Próximo passo pediátrico** (ver fim) |
| 14 | Children 2025;13:1650 (MDPI): modelo de forma de pulmão e caixa torácica pediátrica 1 a 16 anos | forma vs idade a tamanho constante | artigo aberto [busca web] | verificar suplemento | — | Ler e extrair os modos principais por idade |
| 15 | PediCXR (VinDr) | 9.125 RX pediátricos com caixas | PhysioNet (credenciado) | dataset | — | Só validação 2D, não 3D |
| 16 | Aorta, traqueia, carina em RX 2D | já coberto | CXAS (MIT) em `repos_rx.md` #1 | — | sim | Já em curso; landmarks do CXAS são o melhor âncora vertical para este protótipo |

Lacunas confirmadas: nenhum repositório de análise 2D de CXR com **perfil** além de CXAS (lateral 177 classes);
nenhuma malha torácica pediátrica aberta; nenhum SSM torácico aberto e permissivo.

## Protótipo: deformação de template (CPU, sem aprendizado)

Código novo, nenhum arquivo compartilhado alterado:

- `backend/proto/build_bp3d_template.py`: voxeliza (2 mm) pulmões (união dos lobos), coração, traqueia, aorta, coluna
  (C3 a L5), esterno, costelas + cartilagens, clavículas e escápulas do BodyParts3D em `backend/proto/data/bp3d_thorax_template.npz`
  (238 KB; **obra derivada CC BY-SA 2.1 JP**: manter atribuição). Volumes do template: pulmão D 1,9 L, E 1,7 L, coração 0,35 L.
  Dois FMA de cartilagem costal vêm bilaterais e são cortados na linha média.
- `backend/app/recon3d/proto_template.py`: o ajuste. Em vez de inscrever uma superelipse por corte, **a seção transversal
  real do template em cada altura é reescalada** para caber na caixa látero-lateral da PA e antero-posterior do perfil.
  1. Registro vertical: reta global (âncoras: topo e base de pulmões, coração, esterno, traqueia, descartando as truncadas
     pela borda) ou por estrutura quando ela não toca a borda.
  2. Sem máscara no perfil (pulmões): profundidade pelo **quadro AP** da linha (borda posterior da coluna e anterior do
     esterno do perfil do paciente, vs o mesmo no template). Sem máscara na PA: escala isotrópica.
  3. Costelas, clavículas e escápulas (finas, oblíquas): afim global em x (caixa da PA) mais quadro AP; sem snap à máscara.
  4. Snap às silhuetas (união com a extrusão da PA e do perfil), marching cubes, Taubin, GLB.
- `backend/app/recon3d/proto_adapter.py`: `reconstruct_template(frontal, lateral)` com o **mesmo contrato** de
  `reconstruct` (GLB, lista `Recon3DMesh`, texto de método em pt-BR, mesma `medlens_texture` para "imagem real").
- `docs/planning/patches/recon3d_template_flag.patch`: gancho de 10 linhas em `recon3d/__init__.py`, atrás de
  `MEDLENS_RECON3D_TEMPLATE=1`, com queda silenciosa para o visual hull.
- `backend/proto/{pax_pairs,render,eval_template,make_figs}.py` e `backend/tests/test_proto_template.py` (7 testes; `test_recon3d.py` continua verde).

Visual: `docs/research/repos_rx_3d_fig/compare_*.png` (linha 1 recon3d atual; linha 2 template sem costelas; linha 3 com
costelas; colunas PA, perfil, oblíqua). O template dá arco aórtico curvo, coluna com corpos vertebrais, esterno,
costelas oblíquas e coração com forma de coração; o visual hull dá blocos.

### Resultados em PAX-Ray++ (sintético de TC, CC BY-NC, só avaliação; máscaras = pseudo-rótulo)

**A. Dice de silhueta reprojetada (malha rasterizada) nas duas vistas, N = 80 pares aleatórios (seed 0), mesmas máscaras
de entrada nos dois métodos, grid 256.** O perfil do PAX-Ray++ não tem máscara de pulmão, então pulmão só tem PA.

| Estrutura | Vista | recon3d atual | template |
|---|---|---|---|
| Pulmão E / D | PA | 0,985 / 0,986 | 0,991 / 0,991 |
| Coração | PA / perfil | 0,871 / 0,963 | 0,986 / 0,987 |
| Aorta | PA / perfil | 0,904 / 0,840 | 0,969 / 0,954 |
| Traqueia | PA / perfil | 0,849 / 0,935 | 0,833 / 0,906 |
| Coluna | PA / perfil | 0,866 / 0,942 | 0,975 / 0,956 |
| Esterno | PA / perfil | 0,889 / 0,934 | 0,982 / 0,951 |

Tempo por par (CPU): recon3d 1,5 s; template 3,9 s (1,5 s de ajuste + malhas).
**Leitura honesta:** isto mede **consistência com as silhuetas de entrada**, não exatidão 3D (um visual hull perfeito
daria ~1,0). O ganho vem de o template não usar o fechamento e o escavamento do recon3d; a perda na traqueia (máscara
fina, de 1 a 3 voxels) é real. Não há verdade 3D aqui.

**B. Prior de profundidade AP prevista só pela PA (teste fora da amostra: template é de outro indivíduo), N = 400 pares.**
Erro relativo médio por corte vs largura AP real do perfil. "prior recon3d" = fração fixa da largura (`_DEPTH_PRIOR`,
reimplementada no avaliador; não chama `reconstruct`).

| Estrutura | prior recon3d | template iso (por corte) | template k mediano | template combinado |
|---|---|---|---|---|
| Coração | **17%** (10,4 mm) | 19% | 50% | 59% |
| Aorta | 35% | 29% | **27%** | 32% |
| Traqueia | 70% | 43% | 32% | **21%** |
| Coluna | 26% | 28% | **14%** | 24% |
| Esterno | 133% | 34% | **33%** | 62% |

Seleção do modo em metade dos pares e relato na outra metade (N=200): aorta 35 para 28%, traqueia 72 para 22%, coluna
26 para 15%, esterno 136 para 33%; **coração piora levemente (17 para 20%)**: a regra 0,8 x largura já é boa para o
coração. Conclusão: o template ajuda onde a razão largura/profundidade não é constante (traqueia, coluna, esterno,
aorta) e não ajuda no coração.

**Volumes (média, N=80, não validados sem TC):** pulmão D/E recon3d 2,9/2,2 L vs template 1,6/1,3 L; coração 530 vs 337 mL;
aorta 305 vs 203 mL. As diferenças são grandes e **sem verdade 3D não sei qual é mais próxima do real** (volume pulmonar
em TC inspiratória costuma ser maior que o do template). Isso é o ponto que só o bench DRR/TotalSegmentator (C4 do plano
R6) resolve.

### Limites

- Um único template (macho adulto, BodyParts3D 3.0); sem variabilidade de forma (SSM). Quadro AP e escala x por corte
  mascaram parte disso.
- Costelas/clavículas/escápulas são do template, afins ao tórax: rotulado "(modelo)" no adaptador; não medido.
- Pulmões sem máscara de perfil dependem de coluna e esterno segmentados no perfil (no app real, `seg_lateral`
  acerta coluna com IoU 0,29: erro propaga).
- **Pediatria: não validado.** O ajuste por silhueta adapta largura, altura e profundidade, mas a forma do corte
  (costelas horizontais, tórax mais redondo, coração relativamente maior, timo) é de adulto. Weaver 2014 mostra que o
  ângulo das costelas e a cifose mudam com a idade.
- Dice de silhueta alto não prova forma 3D correta.

## Recomendação (ordem)

1. **Medir o 3D de verdade** (C4 do plano R6): TC aberta + TotalSegmentator + DiffDRR gera PA, perfil e verdade 3D; comparar
   recon3d e template por Dice volumétrico e distância de Hausdorff. Decide a discrepância de volumes e valida o prior.
2. Se o template ganhar: ligar `MEDLENS_RECON3D_TEMPLATE` (patch pronto), usar o template só para estruturas
   com forma ruim no visual hull (traqueia, coluna, esterno, aorta, costelas) e manter regra 0,8 para coração.
3. Trocar o template único por um **SSM de 2 a 3 modos** extraído de TotalSegmentator em TC aberta, e pediátrico por
   faixa etária (0 a 2, 2 a 8, 8 a 16 anos) a partir de Pediatric-CT-SEG, com escala por idade de Weaver 2014.
4. Usar landmarks do CXAS (carina, ápices, cúpulas) como âncoras verticais no lugar das caixas de máscara.
