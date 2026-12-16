# recon3d — reconstrução 3D aproximada do tórax (PA/AP + perfil)

Casco visual (visual hull) das máscaras 2D + priors anatômicos. **Não é TC**: é um modelo de ensino.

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
