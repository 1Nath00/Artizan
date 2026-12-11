# Configurar PostgreSQL

Artizan usa SQLModel sobre SQLAlchemy y aplica cambios de esquema con Alembic.

## Requisitos

- PostgreSQL 12 o posterior.
- Dependencias instaladas con `pip install -r requirements.txt`.

## Crear la base de datos

Con un usuario administrador de PostgreSQL:

```sql
CREATE DATABASE artizan_db;
CREATE USER artizan_user WITH PASSWORD 'tu-contraseña-segura';
GRANT ALL PRIVILEGES ON DATABASE artizan_db TO artizan_user;
```

En PostgreSQL 15 o posterior, concede acceso al esquema:

```sql
\c artizan_db
GRANT ALL ON SCHEMA public TO artizan_user;
```

## Configurar la aplicación

En `.env`:

```env
DATABASE_URL=postgresql://artizan_user:tu-contraseña-segura@localhost:5432/artizan_db
```

No publiques la URL real ni guardes credenciales en el repositorio.

## Aplicar migraciones

Desde la raíz:

```powershell
alembic current
alembic upgrade head
alembic current
```

## Comprobar la conexión

```powershell
psql -U artizan_user -d artizan_db
```

```sql
\dt
\d users
\q
```

Después inicia la aplicación:

```powershell
uvicorn app.main:app --reload
```
