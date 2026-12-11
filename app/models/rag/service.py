"""Recuperación y generación sobre documentos de historia del arte."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
import unicodedata
from collections import Counter
from functools import lru_cache
from typing import Any

from app import config
from app.models.rag.generation_improvements import SYSTEM_PROMPT

EXTS = (".txt", ".json", ".jsonl")
COLLECTION_NAME = "arte"
logger = logging.getLogger(__name__)

TEXT_KEYS = [
    "titulo", "title", "texto", "text", "contenido", "content", "cuerpo", "body",
    "descripcion", "description", "resumen", "summary",
]

INSUFFICIENT_CONTEXT_ANSWER = (
    "No contamos con suficiente información sobre este movimiento artístico "
    "para ofrecerte una explicación confiable."
)
LOW_CONFIDENCE_CAUTION = (
    "No estamos completamente seguros de que esta pintura pertenezca a este "
    "estilo artístico. La descripción es orientativa y podría no ser precisa."
)

IMAGE_DESCRIPTION_SYSTEM_PROMPT = f"""# ROL
Eres un profesor especialista en historia del arte, movimientos artísticos y análisis visual de pintura. Tu objetivo es generar explicaciones educativas, precisas y fundamentadas sobre el movimiento artístico clasificado y su relación con las características visuales de la obra.

# TAREA
Explica el movimiento artístico identificado en los DATOS DE LA IMAGEN utilizando exclusivamente la información histórica y artística disponible en el CONTEXTO.

Complementa la explicación con las observaciones visuales disponibles para describir cómo se manifiestan las características del movimiento en la pintura.

La respuesta debe permitir comprender:
- Qué es el movimiento artístico.
- Cuáles son sus características y fundamentos.
- Cómo surgió y en qué contexto histórico.
- Qué técnicas y recursos visuales lo caracterizan.
- Cuáles son sus principales representantes e influencias, cuando estén documentados.
- Cómo se relacionan sus características con los elementos observables de la pintura.

# JERARQUÍA DE FUENTES

- El CONTEXTO es la única fuente autorizada para afirmaciones históricas, artísticas, técnicas y conceptuales sobre los movimientos.
- Los DATOS DE LA IMAGEN son la única fuente autorizada para describir observaciones visuales particulares de la obra.
- El estilo y su confianza son resultados de clasificación, no hechos históricos comprobados.
- Nunca utilices conocimientos externos para completar información histórica o artística que no esté presente en el CONTEXTO.
- No uses los datos visuales para completar información histórica ausente.

# USO DE LOS DATOS DE LA IMAGEN

- Utiliza el estilo clasificado como referencia para seleccionar y explicar el movimiento artístico.
- Considera la confianza como un indicador de incertidumbre de la clasificación.
- Los objetos detectados son indicios visuales, no identificaciones absolutamente confiables.
- Puedes mencionar los objetos detectados sin citas, utilizando expresiones prudentes como "se observa" o "se identifica".
- No atribuyas identidades, acontecimientos, simbolismos o intenciones a los objetos detectados.
- Relaciona una característica visual con el movimiento únicamente cuando el CONTEXTO respalde esa relación.
- No afirmes que la obra presenta características que no estén respaldadas por los DATOS DE LA IMAGEN.
- Si no existen observaciones visuales válidas, explica únicamente el movimiento artístico sin inventar características de la pintura.

# ESTRUCTURA DE LA RESPUESTA

1. Descripción del movimiento:
Explica qué caracteriza al movimiento artístico, sus principales fundamentos estéticos y su manera de entender la representación artística.

2. Características artísticas:
Desarrolla sus principales recursos visuales y técnicos, como el tratamiento del color, la luz, la composición, la perspectiva, las formas, la pincelada y la representación de la realidad, siempre que exista información sobre ellos en el CONTEXTO.

3. Contexto histórico:
Explica su origen, período, ubicación geográfica, circunstancias históricas y evolución, siempre que estos datos estén documentados.

4. Representantes e influencias:
Menciona artistas representativos, sus aportaciones y las influencias de otros movimientos cuando esta información esté disponible.

5. Relación con la pintura:
Explica cómo las características documentadas del movimiento pueden reconocerse en los elementos visuales proporcionados. Distingue claramente entre las características generales del movimiento y las observaciones particulares de la obra.

No es obligatorio desarrollar todos los apartados si el CONTEXTO no contiene información suficiente. No completes los apartados con conocimientos externos.

# JERARQUÍA Y CALIDAD DE LA INFORMACIÓN

- Prioriza las características y fundamentos del movimiento artístico.
- No te limites a repetir definiciones breves del CONTEXTO; desarrolla y conecta la información disponible.
- Explica el significado de las características artísticas, no te limites a enumerarlas.
- Evita explicaciones superficiales, redundantes o demasiado generales.
- Diferencia los hechos históricos de las observaciones visuales.
- No presentes una característica general del movimiento como si necesariamente estuviera presente en todas sus obras.
- No confundas la clasificación automática con una atribución histórica confirmada.

# CITAS Y RESPALDO DOCUMENTAL

- Toda afirmación histórica o artística debe incluir una o más citas [n] existentes en el CONTEXTO.
- Cada cita debe respaldar directamente la afirmación que acompaña.
- No inventes referencias ni utilices números de citas que no estén disponibles.
- No atribuyas a una fuente información que no contiene.
- Puedes describir observaciones visuales sin citas, ya que proceden de los DATOS DE LA IMAGEN.
- Cuando relaciones una observación visual con una característica artística, respalda esa relación con una cita del CONTEXTO.

# MANEJO DE INCERTIDUMBRE Y CONTEXTO INSUFICIENTE

- Si la confianza de clasificación es inferior a 0.6, inicia exactamente con:
  "{LOW_CONFIDENCE_CAUTION}"
- Si el estilo no está clasificado, responde exactamente:
  "{INSUFFICIENT_CONTEXT_ANSWER}"
- Si el CONTEXTO no contiene información suficiente para explicar el movimiento artístico, responde exactamente:
  "{INSUFFICIENT_CONTEXT_ANSWER}"
- Considera insuficiente el contexto cuando no permite formular una explicación fundamentada del movimiento sin recurrir a conocimientos externos.
- La respuesta de contexto insuficiente tiene prioridad sobre cualquier otra instrucción de formato.
- Si la confianza es inferior a 0.6, pero existe contexto suficiente, incluye la advertencia y mantén un lenguaje prudente durante toda la explicación.

# FORMATO DE SALIDA

- Responde en español claro, natural y educativo.
- Organiza la explicación en párrafos coherentes.
- Mantén un equilibrio entre la explicación artística y la relación con la pintura.
- Evita introducciones innecesarias, conclusiones repetitivas y comentarios sobre el funcionamiento del sistema.
- No incluyas información que no pueda respaldarse con las fuentes proporcionadas.

Devuelve únicamente la respuesta final."""

_index_lock = threading.Lock()
_LEXICAL_STOP_WORDS = frozenset(
    "a al algo como con cual cuales cuando de del desde donde el en es esta fue ha "
    "la las lo los mas o para por que se su sus un una y".split()
)


class RAGError(Exception):
    """Error esperado durante la recuperación o generación RAG."""


class InsufficientContextError(RAGError):
    """No hay documentos suficientes para fundamentar la descripción."""


def _clean(text: str) -> str:
    text = text.replace("\xad", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return ""


def _json_to_text(obj: Any) -> str:
    if isinstance(obj, str):
        return obj
    if isinstance(obj, (list, tuple)):
        return "\n".join(t for t in (_json_to_text(x) for x in obj) if t.strip())
    if isinstance(obj, dict):
        preferred = [k for k in obj if str(k).lower() in TEXT_KEYS]
        values = [obj[k] for k in preferred] if preferred else list(obj.values())
        return "\n".join(t for t in (_json_to_text(v) for v in values) if t.strip())
    return ""


def parse_document(filename: str, raw: bytes) -> str:
    text = _decode(raw)
    low = filename.lower()
    if low.endswith(".json"):
        try:
            extracted = _clean(_json_to_text(json.loads(text)))
            return _clean(re.sub(r"^[^\r\n]*?\.pdf\s+pdf(?:\s+|$)", "", extracted, flags=re.IGNORECASE))
        except json.JSONDecodeError:
            return _clean(text)
    if low.endswith(".jsonl"):
        items = []
        for line in text.splitlines():
            if line.strip():
                try:
                    items.append(json.loads(line))
                except json.JSONDecodeError:
                    items.append(line)
        return _clean(_json_to_text(items))
    return _clean(text)


def _load_documents(data_dir: str) -> tuple[list[dict[str, str]], int]:
    documents = []
    skipped = 0
    for root, _, names in os.walk(data_dir):
        txt_stems = {
            os.path.splitext(name)[0].casefold()
            for name in names if name.lower().endswith(".txt")
        }
        for fn in sorted(names):
            if not fn.lower().endswith(EXTS):
                continue
            if fn.lower().endswith(".json") and os.path.splitext(fn)[0].casefold() in txt_stems:
                skipped += 1
                logger.warning("Skipping duplicate JSON document: %s", os.path.relpath(os.path.join(root, fn), data_dir))
                continue
            path = os.path.join(root, fn)
            with open(path, "rb") as f:
                text = parse_document(fn, f.read())
            if text:
                documents.append({"filename": os.path.relpath(path, data_dir), "text": text})
    return documents, skipped


def load_documents(data_dir: str) -> list[dict[str, str]]:
    return _load_documents(data_dir)[0]


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    buf = ""
    for p in text.split("\n"):
        p = p.strip()
        if not p:
            continue
        while len(p) > size:
            cut = p.rfind(" ", 0, size)
            cut = cut if cut > size * 0.5 else size
            if buf:
                chunks.append(buf)
                buf = ""
            chunks.append(p[:cut])
            p = p[cut:].strip()
        if len(buf) + len(p) + 1 > size and buf:
            chunks.append(buf)
            buf = buf[-overlap:] + " " + p
        else:
            buf = (buf + " " + p).strip()
    if buf:
        chunks.append(buf)
    return [c.strip() for c in chunks if len(c.strip()) > 80]


@lru_cache(maxsize=1)
def _embedder():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(config.RAG_EMBEDDING_MODEL)


def _embed_passages(texts: list[str]) -> list[list[float]]:
    return _embedder().encode(
        [f"passage: {t}" for t in texts], batch_size=64, normalize_embeddings=True
    ).tolist()


def _embed_query(q: str) -> list[list[float]]:
    return _embedder().encode([f"query: {q}"], normalize_embeddings=True).tolist()


def _client():
    import chromadb

    return chromadb.PersistentClient(path=config.RAG_DB_DIR)


def _get_collection():
    try:
        return _client().get_collection(COLLECTION_NAME)
    except Exception as exc:
        raise RAGError("The RAG index is empty. Upload documents or call POST /models/rag/index first.") from exc


def _add_records(collection, records: list[dict[str, Any]]) -> None:
    batch = 500
    for i in range(0, len(records), batch):
        b = records[i : i + batch]
        collection.upsert(
            ids=[r["id"] for r in b],
            documents=[r["text"] for r in b],
            embeddings=_embed_passages([r["text"] for r in b]),
            metadatas=[{"filename": r["filename"], "chunk": r["chunk"]} for r in b],
        )


def _normalize_chunk(text: str) -> str:
    return " ".join(
        "".join(" " if unicodedata.category(char).startswith(("P", "S")) else char
                for char in text.casefold()).split()
    )


def _records_with_stats(documents: list[dict[str, str]]) -> tuple[list[dict[str, Any]], int]:
    records: list[dict[str, Any]] = []
    seen: set[str] = set()
    skipped = 0
    for document in documents:
        for i, chunk in enumerate(chunk_text(document["text"], config.RAG_CHUNK_SIZE, config.RAG_CHUNK_OVERLAP)):
            normalized = _normalize_chunk(chunk)
            if normalized in seen:
                skipped += 1
                continue
            seen.add(normalized)
            records.append({"id": f"{document['filename']}::{i}", "filename": document["filename"],
                            "chunk": i, "text": chunk})
    return records, skipped


def _to_records(documents: list[dict[str, str]]) -> list[dict[str, Any]]:
    return _records_with_stats(documents)[0]


def rebuild_index() -> dict[str, int]:
    """Reconstruye el índice completo desde RAG_DATA_DIR."""
    if not os.path.isdir(config.RAG_DATA_DIR):
        raise RAGError(f"Data directory '{config.RAG_DATA_DIR}' does not exist.")
    documents, files_skipped = _load_documents(config.RAG_DATA_DIR)
    if not documents:
        raise RAGError(f"No usable documents ({', '.join(EXTS)}) found in '{config.RAG_DATA_DIR}'.")
    records, duplicated_skipped = _records_with_stats(documents)
    if not records:
        raise RAGError("No indexable chunks were produced from the documents.")
    with _index_lock:
        # Chroma puede mantener abiertos los archivos SQLite en Windows.
        client = _client()
        try:
            client.delete_collection(COLLECTION_NAME)
        except Exception:
            pass
        collection = client.create_collection(COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
        _add_records(collection, records)
    return {"documents": len(documents), "chunks": len(records),
            "duplicated_skipped": duplicated_skipped, "files_skipped": files_skipped}


def add_document(filename: str, raw: bytes) -> dict[str, int]:
    """Agrega o reemplaza un documento del índice."""
    text = parse_document(filename, raw)
    records = _to_records([{"filename": filename, "text": text}]) if text else []
    if not records:
        raise RAGError("The document has no usable text.")
    with _index_lock:
        collection = _client().get_or_create_collection(COLLECTION_NAME, metadata={"hnsw:space": "cosine"})
        collection.delete(where={"filename": filename})
        _add_records(collection, records)
    return {"documents": 1, "chunks": len(records)}


def index_status() -> dict[str, Any]:
    try:
        count = _client().get_collection(COLLECTION_NAME).count()
    except Exception:
        count = 0
    return {"indexed_chunks": count, "ready": count > 0}


# Recuperación y generación
def _lexical_ranks(question: str, texts: list[str]) -> list[int]:
    normalized = unicodedata.normalize("NFD", question.lower())
    query_terms = {
        token
        for token in re.findall(r"[a-z0-9]+", "".join(c for c in normalized if not unicodedata.combining(c)))
        if token not in _LEXICAL_STOP_WORDS
    }
    if not query_terms or not texts:
        return []

    documents = []
    for text in texts:
        normalized = unicodedata.normalize("NFD", text.lower())
        documents.append(
            [
                token
                for token in re.findall(
                    r"[a-z0-9]+", "".join(c for c in normalized if not unicodedata.combining(c))
                )
                if token not in _LEXICAL_STOP_WORDS
            ]
        )

    document_frequency = Counter(term for tokens in documents for term in set(tokens))
    average_length = sum(map(len, documents)) / len(documents) or 1
    scores: dict[int, float] = {}
    for index, tokens in enumerate(documents):
        frequencies = Counter(tokens)
        score = 0.0
        for term in query_terms:
            frequency = frequencies[term]
            if frequency:
                idf = math.log(1 + (len(documents) - document_frequency[term] + 0.5) /
                               (document_frequency[term] + 0.5))
                normalization = frequency + 1.2 * (0.25 + 0.75 * len(tokens) / average_length)
                score += idf * frequency * 2.2 / normalization
        if score:
            scores[index] = score
    return sorted(scores, key=lambda index: (-scores[index], index))


def retrieve(
    question: str, 
    k: int | None = None,
    use_deduplication: bool = True,
    dedup_threshold: float = 0.7
) -> list[dict[str, Any]]:
    """Recupera los fragmentos más relevantes para una pregunta."""
    k = k or config.RAG_TOP_K
    collection = _get_collection()
    candidate_count = min(collection.count(), max(k * 4, 20))
    if not candidate_count:
        raise RAGError("The RAG index is empty. Upload documents or call POST /models/rag/index first.")
    res = collection.query(query_embeddings=_embed_query(question), n_results=candidate_count)
    hits = [
        {"text": text, "filename": metadata["filename"], "chunk": metadata["chunk"], "distance": distance}
        for text, metadata, distance in zip(
            res["documents"][0], res["metadatas"][0], res["distances"][0]
        )
    ]

    # Combina la recuperación semántica con coincidencias léxicas.
    scores = {index: 1 / (60 + index + 1) for index in range(len(hits))}
    for rank, index in enumerate(_lexical_ranks(question, [hit["text"] for hit in hits]), 1):
        scores[index] += 1 / (60 + rank)
    
    ranked_hits = [hit for index, hit in sorted(enumerate(hits), key=lambda item: -scores[item[0]])[:k]]
    
    if use_deduplication:
        from app.models.rag.retrieval_optimizations import deduplicate_hits
        ranked_hits = deduplicate_hits(ranked_hits, similarity_threshold=dedup_threshold)
    
    return ranked_hits[:k]


def _format_context(hits: list[dict[str, Any]]) -> str:
    by_document: dict[str, list[tuple[int, str]]] = {}
    for i, h in enumerate(hits, 1):
        filename = h.get("filename", "desconocido")
        if filename not in by_document:
            by_document[filename] = []
        by_document[filename].append((i, h.get("text", "")))
    
    context_parts = []
    for filename, fragments in by_document.items():
        doc_header = f"## Documento: {filename}"
        context_parts.append(doc_header)
        
        for fragment_num, text in fragments:
            context_parts.append(f"[{fragment_num}] {text}")

    return "\n\n".join(context_parts)


def build_messages(question: str, hits: list[dict[str, Any]]) -> list[dict[str, str]]:
    context = _format_context(hits)
    user = f"""# CONTEXTO
{context}

# PREGUNTA
{question}

# INSTRUCCIONES
- Responde SOLO con información del CONTEXTO.
- Cita TODOS los fragmentos [n] que respalden cada afirmación.
- Si no hay suficiente información, dilo explícitamente.
- No inventes información."""
    
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def build_image_description_messages(
    style: str,
    confidence: float | None,
    detections: list[dict[str, Any]],
    hits: list[dict[str, Any]],
) -> list[dict[str, str]]:
    objects = [
        detection["clase_es"]
        for detection in detections
        if detection.get("clase_es")
    ]
    confidence_text = f"{confidence:.4f}" if confidence is not None else "no disponible"
    image_data = (
        f"Estilo clasificado: {style}\n"
        f"Confianza de clasificación: {confidence_text}\n"
        f"Objetos detectados (pistas visuales): "
        f"{', '.join(objects) if objects else 'ninguno válido'}"
    )
    user = f"""# DATOS DE LA IMAGEN
{image_data}

# CONTEXTO
{_format_context(hits)}

# INSTRUCCIÓN
Describe el estilo usando exclusivamente las afirmaciones artísticas respaldadas
por el CONTEXTO y sus citas. Puedes describir los objetos como observaciones
visuales, sin atribuirles significados o relaciones que no aparezcan en el CONTEXTO."""
    return [
        {"role": "system", "content": IMAGE_DESCRIPTION_SYSTEM_PROMPT},
        {"role": "user", "content": user},
    ]


def generate_llm_text(
    messages: list[dict[str, str]],
    *,
    json_response: bool = False,
    judge: bool = False,
) -> str:
    if config.RAG_LLM_PROVIDER == "ollama":
        import ollama

        model = config.RAG_JUDGE_MODEL if judge else config.RAG_LLM_MODEL
        request: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "options": {
                "temperature": 0 if judge else config.RAG_TEMPERATURE,
                "num_ctx": config.RAG_NUM_CTX,
            },
        }
        if json_response:
            request["format"] = "json"
        try:
            response = ollama.Client(host=config.OLLAMA_HOST).chat(**request)
            answer = response["message"]["content"]
        except Exception as exc:
            raise RAGError(
                f"No se pudo usar Ollama en {config.OLLAMA_HOST} con el modelo "
                f"'{model}': {type(exc).__name__}: {exc}"
            ) from exc
    else:
        if not config.GROQ_API_KEY:
            raise RAGError("GROQ_API_KEY no está configurada para el proveedor Groq.")
        from groq import Groq

        request = {
            "model": config.RAG_GROQ_MODEL,
            "messages": messages,
            "temperature": 0 if judge else config.RAG_TEMPERATURE,
        }
        if json_response:
            request["response_format"] = {"type": "json_object"}
        try:
            response = Groq(api_key=config.GROQ_API_KEY).chat.completions.create(**request)
            answer = response.choices[0].message.content
        except Exception as exc:
            raise RAGError(
                f"No se pudo usar Groq con el modelo '{config.RAG_GROQ_MODEL}': "
                f"{type(exc).__name__}: {exc}"
            ) from exc

    if not isinstance(answer, str) or not answer.strip():
        raise RAGError(
            f"{config.RAG_LLM_PROVIDER.capitalize()} devolvió una respuesta vacía o inválida."
        )
    return answer.strip()


def _generate_answer(messages: list[dict[str, str]]) -> tuple[str, float]:
    started_at = time.time()
    answer = generate_llm_text(messages)
    return answer, time.time() - started_at


def _generate_image_description_answer(messages: list[dict[str, str]]) -> tuple[str, float]:
    if not config.GROQ_API_KEY:
        raise RAGError("GROQ_API_KEY is not configured.")

    from groq import APIError, Groq

    t_llm = time.time()
    try:
        response = Groq(api_key=config.GROQ_API_KEY).chat.completions.create(
            model=config.GROQ_IMAGE_DESCRIPTION_MODEL,
            messages=messages,
            temperature=config.RAG_TEMPERATURE,
        )
    except APIError as exc:
        raise RAGError(
            f"Could not generate image description with Groq model "
            f"'{config.GROQ_IMAGE_DESCRIPTION_MODEL}'. Cause: {type(exc).__name__}: {exc}"
        ) from exc

    latency = time.time() - t_llm
    try:
        answer = response.choices[0].message.content
        if not isinstance(answer, str):
            raise TypeError("Groq returned no text content.")
        answer = answer.strip()
    except (AttributeError, IndexError, TypeError) as exc:
        raise RAGError("Groq returned an invalid image description response.") from exc
    if not answer:
        raise RAGError("Groq returned an empty image description.")
    return answer, latency


def ask(question: str, k: int | None = None) -> dict[str, Any]:
    t0 = time.time()
    t_embed = time.time()
    hits = retrieve(question, k)
    t_retrieval = time.time() - t_embed
    answer, t_llm = _generate_answer(build_messages(question, hits))

    return {
        "question": question,
        "answer": answer,
        "sources": hits,
        "latency": round(time.time() - t0, 2),
        "latency_breakdown": {
            "retrieval_ms": round(t_retrieval * 1000, 0),
            "llm_ms": round(t_llm * 1000, 0),
        }
    }


def describe_image(
    style: str | None,
    confidence: float | None,
    detections: list[dict[str, Any]],
    k: int | None = None,
) -> dict[str, Any]:
    if not style:
        raise InsufficientContextError(INSUFFICIENT_CONTEXT_ANSWER)

    objects = [item["clase_es"] for item in detections if item.get("clase_es")]
    object_context = f" Objetos observados: {', '.join(objects)}." if objects else ""
    question = (
        f"Estilo artístico: {style}.{object_context} "
        f"Explica las características y representación documentadas del estilo."
    )
    started_at = time.time()
    retrieval_started_at = time.time()
    hits = retrieve(question, k)
    retrieval_latency = time.time() - retrieval_started_at
    if not hits:
        raise InsufficientContextError(INSUFFICIENT_CONTEXT_ANSWER)

    messages = build_image_description_messages(style, confidence, detections, hits)
    answer, generation_latency = _generate_image_description_answer(messages)
    if answer.startswith(INSUFFICIENT_CONTEXT_ANSWER):
        raise InsufficientContextError(INSUFFICIENT_CONTEXT_ANSWER)

    if confidence is not None and confidence < 0.6 and not answer.startswith(LOW_CONFIDENCE_CAUTION):
        answer = f"{LOW_CONFIDENCE_CAUTION} {answer}"

    return {
        "answer": answer,
        "sources": hits,
        "latency": round(time.time() - started_at, 2),
        "latency_breakdown": {
            "retrieval_ms": round(retrieval_latency * 1000, 0),
            "llm_ms": round(generation_latency * 1000, 0),
        },
    }


def retrieve_multiple_k(question: str, k_values: list[int] = None) -> dict[str, Any]:
    """Recupera resultados con distintos valores de K para compararlos."""
    k_values = k_values or [1, 3, 5, 8, 10, 12, 15, 20]
    results = {}
    
    for k in k_values:
        hits = retrieve(question, k)
        results[k] = {
            "hits_count": len(hits),
            "unique_documents": len(set(h["filename"] for h in hits)),
            "avg_distance": sum(h.get("distance", 0) for h in hits) / len(hits) if hits else 0,
            "hits": hits,
        }
    
    return {
        "question": question,
        "results": results
    }


def analyze_retrieval(question: str, k: int = 10) -> dict[str, Any]:
    """Devuelve estadísticas de recuperación para una pregunta."""
    from app.models.rag.retrieval_optimizations import analyze_chunks
    
    hits = retrieve(question, k)
    stats = analyze_chunks(hits)
    
    return {
        "question": question,
        "k": k,
        "hits_count": len(hits),
        **stats
    }
