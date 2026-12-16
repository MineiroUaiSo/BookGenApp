# Contratos

Modelos: `backend/app/schemas.py` (espelho TS: `frontend/src/types/api.ts`).

## Endpoints REST (prefixo `/api`)

| Método | Rota | Corpo | Resposta |
|---|---|---|---|
| GET | `/health` | – | `{"status":"ok","ai_available":bool,"models":{...}}` |
| POST | `/ingest` | multipart `files[]` (vários arquivos, inclusive pasta inteira; campo `relative_paths[]` opcional) | `IngestResponse` |
| GET | `/studies` | – | `StudyInfo[]` |
| GET | `/studies/{study_id}` | – | `StudyInfo` |
| GET | `/instances/{instance_id}/render.png?wc=&ww=&filter=&strength=&sigma=&source=` | – | PNG 8-bit (ver "Filtros de realce") |
| GET | `/rx/filters` | – | `{"filters": RxFilterSpec[], "aviso": str}` |
| POST | `/ecg/{study_id}/analyze?ai=true` | `{"instance_id"?: str, "layout"?: "3x4+1"|"6x2"|"12x1"|"auto"}` | `ECGAnalysis` |
| POST | `/rx/{study_id}/analyze?ai=true` | `{"instance_ids"?: str[]}` | `RXAnalysis` |
| POST | `/rx/{study_id}/recon3d` | `{"frontal_id"?: str, "lateral_id"?: str}` | `Recon3DResult` |
| GET | `/recon3d/{study_id}/model.glb` | – | glb binário |

### Filtros de realce (RX) — `render.png?filter=`

Realce **visual** para estudo: não altera medidas nem segmentação, pode criar artefatos (halo, ruído) e **não é
evidência diagnóstica**; os filtros não afetam a imagem enviada à IA. Implementação: `backend/app/rx/filters.py`
(numpy/scipy/scikit-image; inspirado em robocorp/example-x-ray-image-processing, Apache-2.0). Espelho no frontend:
`frontend/src/features/rx/filters.ts` (fallback local idêntico) e `listRxFilters()`/`renderUrl()` em `api/client.ts`.

- Sem `filter` e sem `source` = comportamento anterior (arquivo original + janela `wc`/`ww`).
- `source=original` (padrão): filtra o arquivo original (em cinza). `source=analysis`: usa a imagem **normalizada pela
  análise de RX** (polaridade, `rot90` e recorte já corrigidos — a mesma de `image_png_b64`, sobre a qual as máscaras e
  medidas são desenhadas), então a legenda continua alinhada; `wc`/`ww` não se aplicam. Fonte: artefato
  `rx_norm_<instance_id>.png` gravado por `_analyze_images` (PHI: fica em `studies/<id>/artifacts`, sai com o estudo
  na exclusão/retenção, mesma autenticação `MEDLENS_API_TOKEN`); sem artefato, o último resultado em memória.
- `sigma` em pixels de uma imagem de 1024 px (escala por `max(H,W)/1024`); lado > 2048 é reduzido, filtrado e
  reampliado. Saídas de borda reescaladas pelos percentis 1–99,5. Parâmetro que o filtro não usa é ignorado.
- Erros: instância inexistente 404; `filter`/`source` desconhecido ou parâmetro fora da faixa 422 (mensagem lista os
  válidos); `source=analysis` antes de analisar 409 ("Analise o estudo primeiro…"). Não exposto no `medlens-api`.

| id | implementação | parâmetros (faixa, padrão) | dica (tooltip) |
|---|---|---|---|
| `none` | identidade | – | Imagem original |
| `clahe` | `skimage.exposure.equalize_adapthist` (clip = 0,01 × strength) | strength 0,5–4 (1) | Realça regiões de baixo contraste: retrocardíaco, bases, partes moles |
| `unsharp` | `skimage.filters.unsharp_mask` | sigma 1–8 (2), strength 0,5–3 (1,5) | Acentua contornos finos: trama vascular, linhas, borda de nódulo |
| `edges` | gaussiana no domínio de Fourier (`ndi.fourier_gaussian`) → `ndi.prewitt` x/y → magnitude | sigma 1–6 (2) | Bordas: linha pleural (pneumotórax), contorno das costelas e do diafragma |
| `gradient` | `ndi.gaussian_gradient_magnitude` | sigma 1–6 (2) | Transições de densidade: cortical das costelas, silhueta cardíaca |
| `log` | `−ndi.gaussian_laplace` | sigma 1–8 (3) | Estruturas arredondadas pequenas (nódulo, granuloma) e linhas finas |
| `sobel` | `ndi.sobel` x/y → magnitude | – | Bordas sem suavização (corticais, traços de fratura); mais ruidoso |
| `invert` | 255 − x | – | Negativo: alguns nódulos e linhas ficam mais evidentes |
| `bone` | janela p55–p99,7 + gama 0,8 + unsharp leve | strength 0,5–2 (1) | "Janela óssea": costelas, clavículas, coluna |
| `soft` | janela p1–p80 + CLAHE leve | – | Partes moles/parênquima: opacidades tênues |

`RxFilterSpec = {id, label, hint, params: {nome: {label, min, max, default, step}}}`.

Imagens/fotos enviadas a `/ingest` viram um estudo com uma série `modality=UNKNOWN` até
que o usuário escolha ECG ou RX (ou a heurística decida); o frontend chama o analisador escolhido.

## Interfaces Python internas (para os agentes respeitarem)

```python
# app/store.py
class Store:
    def save_study(self, study: StudyInfo) -> None
    def get_study(self, study_id: str) -> StudyInfo | None
    def list_studies(self) -> list[StudyInfo]
    def instance_path(self, instance_id: str) -> Path      # arquivo original salvo
    def put_artifact(self, study_id: str, name: str, data: bytes) -> Path
    def get_artifact(self, study_id: str, name: str) -> Path | None
store: Store   # singleton, raiz em $MEDLENS_DATA (padrão ./data)

# app/dicom/render.py
def load_dicom(path) -> pydicom.Dataset
def render_to_uint8(ds, wc: float|None=None, ww: float|None=None) -> np.ndarray   # HxW uint8
def pixel_spacing_mm(ds) -> tuple[float,float] | None

# app/ecg/ingest/__init__.py
def load_ecg(path: Path) -> ECGSignal          # despacha por tipo (DICOM, XML, CSV, WFDB, imagem)
# app/ecg/digitize/__init__.py
def digitize_image(img: np.ndarray, layout: str = "auto") -> ECGSignal
# app/ecg/analysis/__init__.py
def analyze_signal(signal: ECGSignal, study_id: str) -> ECGAnalysis   # sem IA
# app/ecg/conduction.py
def conduction_timeline(gm: GlobalMeasurements, waves: list[Wave]) -> list[ConductionPhase]

# app/rx/__init__.py
def analyze_image(img_uint8: np.ndarray, instance_id: str, ds: pydicom.Dataset|None) -> RXImageAnalysis
def study_findings(images: list[RXImageAnalysis]) -> list[Finding]
# app/recon3d/__init__.py
def reconstruct(frontal: RXImageAnalysis, lateral: RXImageAnalysis) -> tuple[bytes, list[Recon3DMesh], str]  # glb, meshes, method

# app/llm/__init__.py
def ai_available() -> bool
def ecg_report(analysis: ECGAnalysis, image_png: bytes | None) -> AIReport
def rx_report(analysis: RXAnalysis) -> AIReport
# app/knowledge/__init__.py
def load_criteria(domain: Literal["ecg","rx"]) -> list[dict]
def reference(id: str) -> Reference
```

Dependências pesadas (torch, torchxrayvision, neurokit2, opencv) devem ser importadas
de forma preguiçosa e com fallback, para que os testes rodem sem elas.
