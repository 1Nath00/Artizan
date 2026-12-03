from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any


@dataclass
class MigrationSummary:
    total_found: int = 0
    total_valid: int = 0
    total_uploaded: int = 0
    total_inserted: int = 0
    total_skipped: int = 0
    total_invalid: int = 0
    total_errors: int = 0
    total_conflicts: int = 0
    total_planned: int = 0
    total_normalized: int = 0

    def text(self) -> str:
        return "\n".join(
            (
                "RESUMEN DE MIGRACIÓN",
                "",
                f"Total de imágenes encontradas: {self.total_found}",
                f"Total de imágenes válidas: {self.total_valid}",
                f"Total de imágenes subidas: {self.total_uploaded}",
                f"Total de registros insertados: {self.total_inserted}",
                f"Total de imágenes omitidas: {self.total_skipped}",
                f"Total de archivos inválidos: {self.total_invalid}",
                f"Total de errores: {self.total_errors}",
                f"Total de conflictos: {self.total_conflicts}",
                f"Total de operaciones planificadas: {self.total_planned}",
                f"Total de registros normalizados: {self.total_normalized}",
            )
        )


class MigrationReport:
    def __init__(self, path: Path, *, append: bool = False) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if not append:
            self.path.write_text("", encoding="utf-8")

    def write(self, record: dict[str, Any]) -> None:
        completed = dict(record)
        completed.setdefault(
            "timestamp",
            datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        with self.path.open("a", encoding="utf-8") as output:
            output.write(json.dumps(completed, ensure_ascii=False) + "\n")

    def write_summary(self, summary: MigrationSummary) -> Path:
        summary_path = self.path.with_suffix(".summary.json")
        summary_path.write_text(
            json.dumps(asdict(summary), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return summary_path

    @staticmethod
    def load_latest(path: Path) -> dict[tuple[str, str], dict[str, Any]]:
        latest: dict[tuple[str, str], dict[str, Any]] = {}
        if not path.exists():
            raise FileNotFoundError(f"No existe el reporte de reanudación: {path}")
        with path.open("r", encoding="utf-8") as source:
            for line_number, line in enumerate(source, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(
                        f"Reporte inválido en {path}, línea {line_number}."
                    ) from exc
                key = (str(record.get("category") or ""), str(record.get("filename") or ""))
                if all(key):
                    latest[key] = record
        return latest
