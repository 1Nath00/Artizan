# Artizan

API de FastAPI para gestionar usuarios, imágenes y pinturas, clasificar imágenes
con modelos de visión y responder preguntas de historia del arte mediante RAG.

## Funciones principales

- Registro, inicio de sesión y autenticación con JWT.
- Carga de imágenes a almacenamiento local o Cloudinary.
- Clasificación de estilos con Keras y detección de objetos con YOLO.
- Búsqueda visual de pinturas mediante embeddings DINOv2 y ChromaDB.
- Consulta, filtro y búsqueda de pinturas por categoría o autor.
- Respuestas basadas en documentos indexados, con referencias a las fuentes.
- Generación de descripciones de imágenes con Groq.

## Requisitos

- Python 3.10 o posterior.
- PostgreSQL.
- Credenciales de Cloudinary para la carga de imágenes.
- Groq para descripciones con modelos de visión.
- Ollama para la generación de respuestas RAG.

## Instalación

Desde PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

En Linux o macOS, activa el entorno con:

```bash
source .venv/bin/activate
```

Crea un archivo `.env` con la configuración necesaria:

```env
SECRET_KEY=cambia-esta-clave
DATABASE_URL=postgresql://usuario:contraseña@localhost:5432/artizan
UPLOAD_DIR=uploads
MAX_IMAGE_SIZE_MB=10
ALLOWED_ORIGINS=http://localhost:3000

CLOUDINARY_CLOUD_NAME=
CLOUDINARY_API_KEY=
CLOUDINARY_API_SECRET=

GROQ_API_KEY=
GROQ_IMAGE_DESCRIPTION_MODEL=qwen/qwen3.8-27b

OLLAMA_HOST=http://localhost:11434
RAG_LLM_MODEL=llama3.2
RAG_DATA_DIR=rag_data
CHROMA_PATH=rag_db
```

Aplica las migraciones:

```powershell
alembic upgrade head
```

Inicia la API:

```powershell
uvicorn app.main:app --reload
```

- API: `http://localhost:8000`
- Documentación: `http://localhost:8000/docs`

## Rutas principales

### Autenticación

- `POST /auth/register`
- `POST /auth/login`
- `GET /auth/me`

### Imágenes

- `POST /images/upload`
- `POST /images/analyze`
- `POST /images/identify`
- `GET /images/`
- `GET /images/{id}`
- `POST /images/{id}/description`
- `DELETE /images/{id}`

### Pinturas

- `GET /pinturas/`
- `GET /pinturas/search?q=texto`
- `GET /pinturas/categoria/{slug}`
- `GET /pinturas/{id}`

### Modelos y RAG

- `POST /models/cnn/classify`
- `POST /models/nlp/generate`
- `POST /models/rag/ask`
- `POST /models/rag/evaluate/answer`
- `GET /models/rag/evaluate/retrieval`
- `GET /models/rag/evaluate/gold`
- `GET /models/rag/status`
- `POST /models/rag/index`
- `POST /models/rag/documents`

La especificación disponible en `/docs` es la referencia actual de parámetros
y respuestas.

## Índice visual

Para crear el índice visual de pinturas:

```powershell
python -m scripts.indexar_imagenes
```

Las categorías y el modelo pueden configurarse con `CATEGORIA_IDS_INDEXAR`,
`NOMBRE_COLECCION_IMAGENES`, `MODELO_EMBEDDINGS_IMAGEN` y los umbrales de
similitud definidos en `.env`.

## Migración de pinturas

La carga a Cloudinary y PostgreSQL se explica en
[scripts/migration_cloudinary/README.md](scripts/migration_cloudinary/README.md).

## Pruebas

```powershell
pytest tests/ -v
```

Para la configuración de PostgreSQL, consulta
[POSTGRESQL_SETUP.md](POSTGRESQL_SETUP.md).
