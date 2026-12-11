"""Optimización y análisis de los fragmentos recuperados."""

from __future__ import annotations

import math
import unicodedata
from typing import Any


def normalize_text(text: str) -> str:
    """Normaliza texto para comparación (minúsculas, sin diacríticos)."""
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in decomposed if unicodedata.category(c) != "Mn").strip()


def similarity_score(text1: str, text2: str) -> float:
    """
    Calcula similitud simple entre dos textos usando tokens compartidos.
    Rango: [0, 1], donde 1 es idéntico.
    """
    norm1 = set(normalize_text(text1).split())
    norm2 = set(normalize_text(text2).split())
    
    if not norm1 or not norm2:
        return 0.0
    
    intersection = len(norm1 & norm2)
    union = len(norm1 | norm2)
    
    return intersection / union if union > 0 else 0.0


def deduplicate_hits(
    hits: list[dict[str, Any]], 
    similarity_threshold: float = 0.7
) -> list[dict[str, Any]]:
    """Conserva el primer fragmento de cada grupo considerado duplicado."""
    if not hits:
        return []
    
    deduplicated = []
    seen_texts = []
    
    for hit in hits:
        text = hit.get("text", "")
        is_duplicate = False
        
        for seen_text in seen_texts:
            score = similarity_score(text, seen_text)
            if score >= similarity_threshold:
                is_duplicate = True
                break
        
        if not is_duplicate:
            deduplicated.append(hit)
            seen_texts.append(text)
    
    return deduplicated


def mmr_rerank(
    hits: list[dict[str, Any]],
    query_embedding: list[float],
    embeddings: list[list[float]],
    diversity_weight: float = 0.5,
    k: int | None = None
) -> list[dict[str, Any]]:
    """Reordena los fragmentos con MMR para equilibrar relevancia y diversidad."""
    if not hits or not embeddings:
        return hits
    
    def cosine_similarity(a: list[float], b: list[float]) -> float:
        """Calcula similitud coseno entre dos vectores."""
        dot_product = sum(x * y for x, y in zip(a, b))
        norm_a = math.sqrt(sum(x * x for x in a))
        norm_b = math.sqrt(sum(y * y for y in b))
        
        if norm_a == 0 or norm_b == 0:
            return 0.0
        
        return dot_product / (norm_a * norm_b)
    
    relevance_scores = [
        cosine_similarity(query_embedding, emb)
        for emb in embeddings
    ]
    
    selected_indices = []
    remaining_indices = list(range(len(hits)))
    
    if remaining_indices:
        best_idx = max(remaining_indices, key=lambda i: relevance_scores[i])
        selected_indices.append(best_idx)
        remaining_indices.remove(best_idx)
    
    while remaining_indices:
        mmr_scores = []
        
        for idx in remaining_indices:
            rel_score = relevance_scores[idx]
            
            max_similarity_with_selected = 0.0
            for selected_idx in selected_indices:
                sim = cosine_similarity(embeddings[idx], embeddings[selected_idx])
                max_similarity_with_selected = max(max_similarity_with_selected, sim)
            
            mmr_score = (
                diversity_weight * rel_score - 
                (1 - diversity_weight) * max_similarity_with_selected
            )
            mmr_scores.append((mmr_score, idx))
        
        if mmr_scores:
            _, best_idx = max(mmr_scores)
            selected_indices.append(best_idx)
            remaining_indices.remove(best_idx)
    
    reranked = [hits[i] for i in selected_indices]
    
    if k is not None:
        return reranked[:k]
    
    return reranked


def analyze_chunks(hits: list[dict[str, Any]]) -> dict[str, Any]:
    """Resume duplicación, longitud y procedencia de los fragmentos."""
    if not hits:
        return {
            "cantidad_chunks": 0,
            "chunks_unicos": 0,
            "tasa_duplicacion": 0.0,
            "promedio_longitud": 0,
            "documentos_unicos": 0,
            "distancia_promedio": 0.0,
        }
    
    unique_hits = deduplicate_hits(hits, similarity_threshold=0.7)
    
    return {
        "cantidad_chunks": len(hits),
        "chunks_unicos": len(unique_hits),
        "tasa_duplicacion": 100.0 * (len(hits) - len(unique_hits)) / len(hits),
        "promedio_longitud": sum(len(h.get("text", "")) for h in hits) // len(hits),
        "documentos_unicos": len(set(h.get("filename", "") for h in hits)),
        "distancia_promedio": sum(h.get("distance", 0) for h in hits) / len(hits),
    }
