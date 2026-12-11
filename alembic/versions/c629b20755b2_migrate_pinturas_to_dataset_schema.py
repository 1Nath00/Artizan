"""Migra las pinturas al esquema usado por el dataset.

Revision ID: c629b20755b2
Revises: c5d7f2b3e4a9
Create Date: 2026-04-30 21:04:36.502115

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel
from sqlalchemy.dialects import postgresql

revision: str = 'c629b20755b2'
down_revision: Union[str, Sequence[str], None] = 'c5d7f2b3e4a9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Aplica la migración."""
    op.alter_column('categorias', 'descripcion',
               existing_type=sa.TEXT(),
               type_=sqlmodel.sql.sqltypes.AutoString(),
               existing_nullable=True)
    op.drop_constraint(op.f('categorias_slug_key'), 'categorias', type_='unique')

    op.add_column('images', sa.Column('created_at', sa.DateTime(), nullable=False,
                                      server_default=sa.func.now()))
    op.alter_column('images', 'imagen_url',
               existing_type=sa.TEXT(),
               type_=sqlmodel.sql.sqltypes.AutoString(),
               existing_nullable=False,
               existing_server_default=sa.text("''::text"))
    op.alter_column('images', 'descripcion',
               existing_type=sa.TEXT(),
               type_=sqlmodel.sql.sqltypes.AutoString(),
               existing_nullable=True)
    op.drop_constraint(op.f('fk_images_categoria_id'), 'images', type_='foreignkey')
    op.create_foreign_key(None, 'images', 'categorias', ['categoria_id'], ['id'])
    op.drop_column('images', 'creado_en')
    op.alter_column('images', 'created_at', server_default=None)

    op.drop_constraint(op.f('pinturas_categoria_id_fkey'), 'pinturas', type_='foreignkey')
    op.drop_column('pinturas', 'titulo')
    op.drop_column('pinturas', 'updated_at')
    op.drop_column('pinturas', 'anio')
    op.drop_column('pinturas', 'activa')
    op.drop_column('pinturas', 'imagen_thumb')
    op.drop_column('pinturas', 'orden')
    op.drop_column('pinturas', 'destacada')
    op.drop_column('pinturas', 'artista')
    op.drop_column('pinturas', 'descripcion')
    op.drop_column('pinturas', 'categoria_id')
    op.drop_column('pinturas', 'imagen_url')

    op.add_column('pinturas', sa.Column('autor', sqlmodel.sql.sqltypes.AutoString(),
                                        nullable=False, server_default=''))
    op.add_column('pinturas', sa.Column('nombre', sqlmodel.sql.sqltypes.AutoString(),
                                        nullable=False, server_default=''))
    op.add_column('pinturas', sa.Column('año', sa.Integer(), nullable=True))
    op.add_column('pinturas', sa.Column('categoria', sqlmodel.sql.sqltypes.AutoString(),
                                        nullable=False, server_default=''))
    op.add_column('pinturas', sa.Column('url_imagen', sqlmodel.sql.sqltypes.AutoString(),
                                        nullable=False, server_default=''))
    op.add_column('pinturas', sa.Column('filename_original', sqlmodel.sql.sqltypes.AutoString(),
                                        nullable=False, server_default=''))
    op.create_index(op.f('ix_pinturas_autor'), 'pinturas', ['autor'], unique=False)
    op.create_index(op.f('ix_pinturas_categoria'), 'pinturas', ['categoria'], unique=False)
    op.create_unique_constraint(None, 'pinturas', ['filename_original'])

    op.alter_column('pinturas', 'autor', server_default=None)
    op.alter_column('pinturas', 'nombre', server_default=None)
    op.alter_column('pinturas', 'categoria', server_default=None)
    op.alter_column('pinturas', 'url_imagen', server_default=None)
    op.alter_column('pinturas', 'filename_original', server_default=None)


def downgrade() -> None:
    """Revierte la migración."""
    op.add_column('pinturas', sa.Column('imagen_url', sa.TEXT(), autoincrement=False, nullable=False))
    op.add_column('pinturas', sa.Column('categoria_id', sa.INTEGER(), autoincrement=False, nullable=True))
    op.add_column('pinturas', sa.Column('descripcion', sa.TEXT(), autoincrement=False, nullable=True))
    op.add_column('pinturas', sa.Column('artista', sa.VARCHAR(length=255), autoincrement=False, nullable=True))
    op.add_column('pinturas', sa.Column('destacada', sa.BOOLEAN(), autoincrement=False, nullable=False))
    op.add_column('pinturas', sa.Column('orden', sa.INTEGER(), autoincrement=False, nullable=False))
    op.add_column('pinturas', sa.Column('imagen_thumb', sa.TEXT(), autoincrement=False, nullable=True))
    op.add_column('pinturas', sa.Column('activa', sa.BOOLEAN(), autoincrement=False, nullable=False))
    op.add_column('pinturas', sa.Column('anio', sa.INTEGER(), autoincrement=False, nullable=True))
    op.add_column('pinturas', sa.Column('updated_at', postgresql.TIMESTAMP(), autoincrement=False, nullable=False))
    op.add_column('pinturas', sa.Column('titulo', sa.VARCHAR(length=255), autoincrement=False, nullable=False))
    op.create_foreign_key(op.f('pinturas_categoria_id_fkey'), 'pinturas', 'categorias', ['categoria_id'], ['id'], ondelete='SET NULL')
    op.drop_constraint(None, 'pinturas', type_='unique')
    op.drop_index(op.f('ix_pinturas_categoria'), table_name='pinturas')
    op.drop_index(op.f('ix_pinturas_autor'), table_name='pinturas')
    op.drop_column('pinturas', 'filename_original')
    op.drop_column('pinturas', 'url_imagen')
    op.drop_column('pinturas', 'categoria')
    op.drop_column('pinturas', 'año')
    op.drop_column('pinturas', 'nombre')
    op.drop_column('pinturas', 'autor')
    op.add_column('images', sa.Column('creado_en', postgresql.TIMESTAMP(), autoincrement=False, nullable=False))
    op.drop_constraint(None, 'images', type_='foreignkey')
    op.create_foreign_key(op.f('fk_images_categoria_id'), 'images', 'categorias', ['categoria_id'], ['id'], ondelete='SET NULL')
    op.alter_column('images', 'descripcion',
               existing_type=sqlmodel.sql.sqltypes.AutoString(),
               type_=sa.TEXT(),
               existing_nullable=True)
    op.alter_column('images', 'imagen_url',
               existing_type=sqlmodel.sql.sqltypes.AutoString(),
               type_=sa.TEXT(),
               existing_nullable=False,
               existing_server_default=sa.text("''::text"))
    op.drop_column('images', 'created_at')
    op.create_unique_constraint(op.f('categorias_slug_key'), 'categorias', ['slug'], postgresql_nulls_not_distinct=False)
    op.alter_column('categorias', 'descripcion',
               existing_type=sqlmodel.sql.sqltypes.AutoString(),
               type_=sa.TEXT(),
               existing_nullable=True)
