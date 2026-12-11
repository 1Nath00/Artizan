# Artizan

API de FastAPI para gestionar usuarios, imágenes y pinturas; clasificar y detectar
contenido visual; identificar obras mediante similitud de embeddings; y consultar
documentos de historia del arte con RAG.

## Funcionalidades

- Registro, inicio de sesión y autenticación JWT.
- Carga de imágenes en Cloudinary, con respaldo local cuando no está configurado.
- Clasificación de estilos artísticos con un modelo Keras.
- Detección de objetos con YOLO.
- Análisis conjunto de clasificación y detección.
- Identificación visual de pinturas mediante DINOv2 y ChromaDB.
- Consulta, búsqueda y filtrado de pinturas por categoría.
- Indexación de documentos de texto y respuestas RAG con Ollama.
- Citas a los documentos utilizados en cada respuesta RAG.
- Evaluación de respuestas, recuperación y conjunto de referencia del RAG.
- Descripciones educativas de imágenes mediante Groq, basadas en el contexto RAG
  y en las detecciones visuales.
- Migración de Alembic y utilidades para importar el dataset y poblar PostgreSQL.

## Requisitos

- Python 3.10 o posterior.
- PostgreSQL.
- Ollama para las respuestas RAG.
- Cloudinary opcional para almacenar imágenes en la nube.
- Groq para generar descripciones de imágenes.
- Modelo Keras en `app/models/cnn/modelo_pinturas_gridsearch.keras`, o acceso a un
  bucket S3 compatible con Railway.
- Modelo YOLO en `yolo11n.pt` o una ruta configurada mediante `YOLO_MODEL_PATH`.

## Instalación

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Copia las variables necesarias a un archivo `.env` y adapta sus valores.

### Aplicación y base de datos

```env
SECRET_KEY=cambia-esta-clave
DATABASE_URL=postgresql://usuario:contraseña@localhost:5432/artizan_db
ALLOWED_ORIGINS=http://localhost:3000
MAX_IMAGE_SIZE_MB=10
```

| Variable | Descripción | Valor predeterminado |
| --- | --- | --- |
| `SECRET_KEY` | Clave para firmar tokens JWT. Debe cambiarse en producción. | `change-this-secret-key-in-production` |
| `DATABASE_URL` | URL SQLAlchemy de PostgreSQL o del motor elegido. | `sqlite:///./artizan.db` |
| `ALLOWED_ORIGINS` | Orígenes CORS separados por comas. | `*` |
| `MAX_IMAGE_SIZE_MB` | Tamaño máximo permitido para imágenes. | `10` |

Aplica las migraciones:

```powershell
alembic upgrade head
```

### Cloudinary

Cloudinary es opcional para las imágenes de usuarios y para el endpoint de
clasificación. Sin `CLOUDINARY_CLOUD_NAME`, la API guarda la imagen localmente.
La migración de pinturas sí requiere las tres credenciales.

```env
CLOUDINARY_CLOUD_NAME=
CLOUDINARY_API_KEY=
CLOUDINARY_API_SECRET=
```

### RAG textual

```env
RAG_DATA_DIR=rag_data
CHROMA_PATH=rag_db
RAG_EMBEDDING_MODEL=sentence-transformers/paraphrase-multilingual-mpnet-base-v2
RAG_LLM_PROVIDER=ollama
RAG_LLM_MODEL=llama3.2
RAG_GROQ_MODEL=llama-3.3-70b-versatile
RAG_CHUNK_SIZE=1000
RAG_CHUNK_OVERLAP=200
RAG_TOP_K=10
RAG_TEMPERATURE=0.2
RAG_NUM_CTX=4096
RAG_JUDGE_MODEL=llama3.2
RAG_MIN_MENTIONS=20
OLLAMA_HOST=http://localhost:11434
```

| Variable | Uso |
| --- | --- |
| `RAG_DATA_DIR` | Directorio con documentos `.txt`, `.json` y `.jsonl`. |
| `CHROMA_PATH` | ChromaDB compartido por el índice textual y visual. |
| `RAG_EMBEDDING_MODEL` | Modelo Sentence Transformers para embeddings. |
| `RAG_LLM_PROVIDER` | Proveedor de generación y juez: `ollama` o `groq`. |
| `RAG_LLM_MODEL` | Modelo de generación y `ask` cuando se usa Ollama. |
| `RAG_GROQ_MODEL` | Modelo usado por generación y juez cuando se usa Groq. |
| `RAG_CHUNK_SIZE` | Tamaño objetivo de cada fragmento. |
| `RAG_CHUNK_OVERLAP` | Solapamiento entre fragmentos. |
| `RAG_TOP_K` | Cantidad predeterminada de fragmentos recuperados. |
| `RAG_TEMPERATURE` | Temperatura de generación de Ollama y Groq. |
| `RAG_NUM_CTX` | Ventana de contexto solicitada a Ollama. |
| `RAG_JUDGE_MODEL` | Modelo usado por la evaluación con juez LLM. |
| `RAG_MIN_MENTIONS` | Menciones mínimas usadas para identificar documentos relevantes. |
| `OLLAMA_HOST` | URL del servidor Ollama. |

En desarrollo local, utiliza `RAG_LLM_PROVIDER=ollama`. En el servidor, configura
`RAG_LLM_PROVIDER=groq` y `GROQ_API_KEY`. La evaluación `/evaluate/gold` usa el
proveedor seleccionado tanto para generar las respuestas como para el juez.
La evaluación `/evaluate/retrieval` solo consulta embeddings y ChromaDB, por lo
que no necesita Ollama ni Groq.

### Descripciones de imágenes

```env
GROQ_API_KEY=
GROQ_IMAGE_DESCRIPTION_MODEL=qwen/qwen3.8-27b
```

Si `GROQ_API_KEY` no existe, no pueden ejecutarse las descripciones con Groq ni
las operaciones RAG configuradas con `RAG_LLM_PROVIDER=groq`.

### Búsqueda visual

```env
CATEGORIA_IDS_INDEXAR=
NOMBRE_COLECCION_IMAGENES=pinturas_imagenes_dino
MODELO_EMBEDDINGS_IMAGEN=facebook/dinov2-small
MODELO_SOLO_LOCAL=true
TORCH_NUM_THREADS=
UMBRAL_ENCONTRADA=0.80
UMBRAL_DUDOSA=0.60
```

- `CATEGORIA_IDS_INDEXAR`: identificadores PostgreSQL separados por comas.
  Si queda vacío, el servicio visual no se inicializa.
- `NOMBRE_COLECCION_IMAGENES`: colección ChromaDB del índice visual.
- `MODELO_EMBEDDINGS_IMAGEN`: modelo DINOv2 de Hugging Face.
- `MODELO_SOLO_LOCAL`: impide descargas desde Hugging Face cuando es `true`.
- `TORCH_NUM_THREADS`: límite opcional de hilos de PyTorch.
- `UMBRAL_ENCONTRADA`: similitud mínima para clasificar como `encontrada`.
- `UMBRAL_DUDOSA`: similitud mínima para clasificar como `dudosa`.

### Modelos Keras y YOLO

Para Keras local:

```env
MODEL_STORAGE=local
YOLO_MODEL_PATH=yolo11n.pt
```

Para descargar el modelo Keras desde un bucket S3 compatible con Railway:

```env
MODEL_STORAGE=railway
BUCKET=
ACCESS_KEY_ID=
SECRET_ACCESS_KEY=
ENDPOINT=
REGION=
MODEL_KEY=
```

Las seis variables del bucket son obligatorias únicamente cuando
`MODEL_STORAGE=railway`. `YOLO_MODEL_PATH` es opcional; si no se define, se usa
`yolo11n.pt` en la raíz.

### Diagnóstico RAG

El script `diagnostico_rag.py` admite una variable adicional:

```env
DIAGNOSTIC_JUDGE_MODEL=qwen2.5:7b
```

Esta variable solo afecta a ese script, no al servicio HTTP.

## Ejecución

Inicia Ollama si utilizarás RAG:

```powershell
ollama serve
ollama pull llama3.2
```

Inicia la API:

```powershell
uvicorn app.main:app --reload
```

- API: `http://localhost:8000`
- Documentación Swagger: `http://localhost:8000/docs`
- Estado básico: `GET /health`

## Endpoints

Salvo registro, inicio de sesión y la identificación visual, los endpoints de
usuarios, imágenes y modelos requieren `Authorization: Bearer <token>`.

### Estado

- `GET /`
- `GET /health`

### Autenticación

- `POST /auth/register`
- `POST /auth/login`
- `GET /auth/me`
- `GET /auth/debug/chroma`

### Imágenes

- `POST /images/upload`
- `POST /images/analyze`
- `GET /images/`
- `GET /images/{image_id}`
- `GET /images/{image_id}/file`
- `POST /images/{image_id}/detect`
- `POST /images/{image_id}/description`
- `DELETE /images/{image_id}`

### Identificación visual

- `POST /identificar`

### Pinturas

- `GET /pinturas/`
- `GET /pinturas/search?q=texto`
- `GET /pinturas/categoria/{slug}`
- `GET /pinturas/{pintura_id}`

### Modelos

- `POST /models/cnn/classify`
- `POST /models/nlp/generate`

### RAG

- `POST /models/rag/ask`
- `POST /models/rag/evaluate/answer`
- `GET /models/rag/evaluate/retrieval`
- `GET /models/rag/evaluate/gold`
- `GET /models/rag/status`
- `POST /models/rag/index`
- `POST /models/rag/documents`

La especificación de `/docs` describe los parámetros y esquemas de respuesta.

## Indexación textual

Para reconstruir el índice desde `RAG_DATA_DIR`:

```powershell
Invoke-RestMethod -Method Post -Uri http://localhost:8000/models/rag/index -Headers @{ Authorization = "Bearer <token>" }
```

También se puede validar el índice con:

```powershell
python validate_rag_index.py
```

## Indexación visual

Configura primero `CATEGORIA_IDS_INDEXAR`. Para indexar:

```powershell
python -m scripts.indexar_imagenes
```

Para recrear solo la colección visual:

```powershell
python -m scripts.indexar_imagenes --reset --yes
```

El script admite `--batch-size`, `--workers` y `--failed-file`.

## Dataset y migración

La importación segura mediante Cloudinary y PostgreSQL se documenta en
[scripts/migration_cloudinary/README.md](scripts/migration_cloudinary/README.md).

También existe un importador directo:

```powershell
python -m scripts.seed_pinturas --dry-run
```

Después de validar:

```powershell
python -m scripts.seed_pinturas
```

## Evaluación y diagnóstico

```powershell
python diagnostico_rag.py
python diagnostico_rag_mejorado.py
python analizar_chunking.py
python validar_rag_mejorado.py
```

Los scripts generan o leen artefactos de diagnóstico locales según la operación.

## Pruebas

```powershell
pytest tests/ -q
```

Para más detalles sobre PostgreSQL, consulta
[POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md).
