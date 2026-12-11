"""Generación de texto con GPT-2 mediante Transformers."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

DEFAULT_MODEL = "gpt2"
MAX_NEW_TOKENS = 200


@lru_cache(maxsize=1)
def _load_pipeline():
    """Carga y reutiliza el modelo de generación."""
    from transformers import pipeline

    return pipeline(
        "text-generation",
        model=DEFAULT_MODEL,
        tokenizer=DEFAULT_MODEL,
        device=-1,
    )


def generate_text(
    prompt: str,
    max_new_tokens: int = 100,
    num_return_sequences: int = 1,
    temperature: float = 0.9,
    top_p: float = 0.95,
    do_sample: bool = True,
) -> list[dict[str, Any]]:
    """Genera continuaciones del texto indicado con GPT-2."""
    if max_new_tokens > MAX_NEW_TOKENS:
        max_new_tokens = MAX_NEW_TOKENS

    generator = _load_pipeline()
    outputs = generator(
        prompt,
        max_new_tokens=max_new_tokens,
        num_return_sequences=num_return_sequences,
        temperature=temperature,
        top_p=top_p,
        do_sample=do_sample,
        pad_token_id=generator.tokenizer.eos_token_id,
    )
    return [{"generated_text": item["generated_text"]} for item in outputs]
