# recon3d — reconstrução 3D aproximada do tórax (PA/AP + perfil)

Casco visual (visual hull) das máscaras 2D + priors anatômicos. **Não é TC**: é um modelo de ensino.

## Híbrido: aorta do atlas BodyParts3D (padrão quando o npz existe)

`MEDLENS_RECON3D_HYBRID` (padrão `aorta`; `off` desliga; `aorta,spine` também troca a coluna). Com o npz do template
disponível, `reconstruct()` mantém o visual hull em tudo e troca **só a malha da aorta** pela do template
(`reconstruct_template`), transladada para que o centróide dos pulmões do template coincida com o do hull (mesma âncora
da bancada C4b). Qualquer erro ou npz ausente cai em silêncio no hull puro. Rótulo e texto do método registram
"forma do atlas BodyParts3D (CC BY-SA) ajustada às silhuetas". Motivo (bancada com CXAS, 16 TCs): o hull infla a aorta
(erro de volume 105%) e o template a reduz a 32% (Dice 0,29 → 0,36). A coluna fica opt-in (HD95 melhor, Dice igual, pior
com perfil ideal). `MEDLENS_RECON3D_TEMPLATE=1` (abaixo) segue com a mesma semântica: reconstrução 100% por template.
Verificação: `python -m bench.recon3d_gt.verify_hybrid_app`.

## Template BodyParts3D (protótipo, desligado por padrão)

`MEDLENS_RECON3D_TEMPLATE=1` faz `reconstruct()` tentar primeiro a deformação de um template torácico
(`proto_adapter.reconstruct_template` + `proto_template.py`). Qualquer falha que não seja `Recon3DUnavailable`
(npz ausente, erro numérico) cai em silêncio no casco visual atual. Sem a variável, nada muda.

O template **não é versionado** (`backend/proto/data/` está no `.gitignore`). Para regenerá-lo:

```bash
# 1. baixar o BodyParts3D (versão 3.0, macho adulto) em STL
git clone --depth 1 https://github.com/Kevin-Mattheus-Moerman/BodyParts3D ~/BodyParts3D
# 2. voxelizar (2 mm) as estruturas torácicas -> backend/proto/data/bp3d_thorax_template.npz
cd backend && python proto/build_bp3d_template.py ~/BodyParts3D/assets/BodyParts3D_data/stl
```

Avaliação do protótipo: `backend/proto/eval_template.py` (pares PAX-Ray, `proto/pax_pairs.py`).

### Licença e atribuição

O npz é **obra derivada do BodyParts3D** e herda **CC BY-SA 2.1 Japan**. Ao redistribuir o npz (ou malhas geradas
a partir dele), incluir: "BodyParts3D, (c) The Database Center for Life Science, licensed under CC Attribution-Share
Alike 2.1 Japan". Não empacotar o npz junto com material de licença incompatível. O código deste diretório não muda
de licença por isso; só o arquivo de dados.
