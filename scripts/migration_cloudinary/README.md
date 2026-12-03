# Subida de imágenes a la nube y migración a PostgreSQL

Este proceso toma imágenes de `dataset`, las sube a un almacenamiento de
imágenes en la nube y crea sus registros en la tabla `pinturas` de PostgreSQL.
Cloudinary es el proveedor configurado actualmente, pero el importador depende
de un contrato común y no de operaciones concretas de Cloudinary.

El contrato está en `cloud_storage.py`: todo proveedor debe devolver un
identificador estable y una URL HTTPS, y expresar conflictos, límites y
errores de autenticación con las excepciones comunes. El adaptador actual
Cloudinary está en `cloudinary_storage.py`.

La subida es deliberadamente idempotente:

- `filename_original` se usa para evitar insertar el mismo registro dos veces.
- `path.stem` se convierte en una clave o identificador estable.
- La implementación actual usa `overwrite=False`; un recurso existente nunca se
  reemplaza.
- Una URL subida con éxito se conserva en el reporte para reintentar una
  inserción de base de datos sin volver a subir la imagen.
- Los errores de límites o autenticación detienen el resto de la ejecución de
  forma controlada.

El adaptador de Cloudinary comprime temporalmente los archivos mayores de 10 MB
antes de subirlos. Esta optimización se implementa en el proveedor porque cada
servicio tiene límites distintos. El archivo original del dataset no se
modifica. Los formatos admitidos son JPG, JPEG, PNG, WEBP y GIF.

## Cambiar o agregar un proveedor

Para usar AWS S3, Azure Blob Storage, Google Cloud Storage u otro servicio:

1. Cree un adaptador que reciba `Path`, categoría, número de reintentos y
   espera inicial.
2. Implemente el protocolo `CloudImageUploader` de `cloud_storage.py`.
3. Devuelva `CloudUploadResult` con una clave estable y una URL pública HTTPS.
4. No sobrescriba objetos existentes salvo que el producto lo solicite
   explícitamente.
5. Traduzca los errores del proveedor a `StorageConflictError`,
   `StorageAuthenticationError`, `StorageLimitError` o `StorageError`.
6. Configure las credenciales únicamente desde variables de entorno.
7. Pase el nuevo adaptador mediante el parámetro `upload` de `migrate(...)` o
   cambie la selección del proveedor en `main`.
8. Añada pruebas con respuestas simuladas; no suba archivos reales en pruebas.

El orquestador, los reportes, la normalización de nombres y la reanudación no
necesitan conocer el SDK concreto del nuevo proveedor.

## Requisitos

Desde la raíz del repositorio:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Configure estas variables en `.env` para el proveedor actual (Cloudinary):

```dotenv
DATABASE_URL=postgresql://usuario:contraseña@host:5432/base
CLOUDINARY_CLOUD_NAME=nombre-cloud
CLOUDINARY_API_KEY=api-key
CLOUDINARY_API_SECRET=api-secret
```

La migración rechaza SQLite y exige que PostgreSQL contenga las tablas
`categorias` y `pinturas` con el esquema esperado. No coloque credenciales en
los reportes, comandos compartidos ni código; `.env` ya está ignorado por Git.

## Estructura esperada

```text
dataset/
  Baroque/
    autor_nombre-de-la-obra-1900.jpg
  Cubism/
  Expressionism/
  Pop_Art/
  Ukiyo_e/
```

Se requiere `autor_nombre.ext` o `autor_nombre-año.ext`. El autor termina en el
primer guion bajo; el resto corresponde al título y al año. Los guiones bajos
adicionales permiten separar palabras internas del título. Un archivo que solo
contiene `autor_año` se considera inválido porque no tiene título.

## Corregir registros existentes

Primero se puede revisar cuántos registros cambiarían:

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --dry-run --normalize-existing-only
```

Para aplicar únicamente esas correcciones, sin subir ni importar imágenes:

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --apply --normalize-existing-only
```

Se puede limitar la corrección a una categoría con `--category`.

## Validación

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --dry-run
```

Para una prueba limitada:

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --dry-run --category Barroco --limit 10
```

`--dry-run` consulta PostgreSQL para validar el esquema y las categorías, pero
no sube imágenes ni inserta registros. La optimización de tamaño la realiza el
adaptador del proveedor; el dataset local no se modifica.

## Ejecución controlada

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --apply --category Barroco --limit 10 --report scripts\migration_cloudinary\reports\barroco-prueba.jsonl
```

Verificar el almacenamiento en la nube y PostgreSQL antes de retirar
`--limit`.

Para migrar una categoría completa:

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --apply --category Cubismo --report scripts\migration_cloudinary\reports\cubismo.jsonl
```

Las categorías aceptadas son `Barroco`, `Cubismo`, `Expresionismo`, `Pop-art` y
`Ukiyo-e`; también se reconocen los nombres de carpeta en inglés.

## Reanudación

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --apply --resume scripts\migration_cloudinary\reports\barroco-prueba.jsonl --report scripts\migration_cloudinary\reports\barroco-prueba.jsonl
```

El reporte JSONL conserva la `secure_url` de una subida exitosa si falla la
inserción. Al reanudar, la inserción se reintenta sin volver a subir la imagen.
Si se usa únicamente `--resume`, se selecciona el reporte JSONL más reciente
del directorio de reportes.
Cuando una ejecución se detuvo por un límite externo, se puede omitir todo el
prefijo ya procesado y continuar después del último archivo exitoso:

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --apply --category Cubismo --start-after fernand-leger_ultima-obra.jpg --report scripts\migration_cloudinary\reports\continuacion.jsonl
```

`--start-after` requiere `--category` y compara por el nombre exacto del archivo
sin distinguir mayúsculas. Puede combinarse con `--resume` para reutilizar URLs
de archivos cuya inserción falló.
Para reintentar casos puntuales se puede repetir `--filename`:

```powershell
python scripts\migration_cloudinary\migrate_dataset.py --apply --category Barroco --filename autor_obra.jpg --filename otro-autor_otra-obra.jpg
```

Los reportes y registros con errores deben revisarse antes de eliminar o
corregir recursos manualmente.

## Resultado y recuperación

Cada archivo JSONL contiene una fila por imagen con `upload_status`,
`database_status`, `secure_url` y el error, si existe. El `.summary.json`
adjunto contiene los totales.

Comportamiento recomendado:

1. Ejecute una prueba con `--dry-run` y `--limit 10`.
2. Ejecute la categoría con `--apply` y un reporte exclusivo.
3. Si termina por un límite o conexión temporal, corrija la causa y use
   `--resume` con ese mismo reporte.
4. Si el proveedor ya aceptó una imagen, la reanudación reutiliza su URL antes
   de insertar el registro.
5. No borre recursos del proveedor manualmente salvo que haya confirmado que no
   están referenciados en PostgreSQL o en un reporte recuperable.

Los reportes se ignoran en Git porque pueden contener URLs de los recursos y
datos operativos de cada ejecución.

## Errores habituales

- **Credenciales faltantes:** complete las variables del proveedor seleccionado.
- **Autenticación HTTP 401/403:** revise permisos, API key y API secret.
- **Límite HTTP 420/429:** espere a que se libere el cupo y reanude.
- **Archivo sobre el límite del proveedor:** el adaptador puede optimizarlo
  automáticamente; si no puede reducirlo, lo reporta sin modificar el
  original.
- **Archivo existente:** no se sobrescribe. Si ya existe en PostgreSQL, se
  registra como conflicto controlado.
- **Nombre inválido:** corrija el nombre local y vuelva a procesar el archivo;
  debe incluir autor y título.

## Compatibilidad del dataset

El parser acepta `autor_nombre.ext` y `autor_nombre-año.ext`. Los guiones y
guiones bajos de autor y título se convierten en espacios; cada palabra queda
con mayúscula inicial. Si el último segmento no es un año válido de cuatro
dígitos, forma parte del nombre de la pintura y el año queda en `None`.
