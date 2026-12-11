import logging
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

LOGS_DIR = Path("logs")
LOGS_DIR.mkdir(exist_ok=True)

logger = logging.getLogger("artizan.requests")
logger.setLevel(logging.INFO)

if not logger.handlers:
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    console_handler.setFormatter(console_formatter)
    
    file_handler = RotatingFileHandler(
        LOGS_DIR / "requests.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=10,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(file_formatter)
    
    logger.addHandler(console_handler)
    logger.addHandler(file_handler)


class LoggingMiddleware(BaseHTTPMiddleware):
    """Registra cada petición HTTP y su tiempo de respuesta."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        method = request.method
        path = request.url.path
        query_params = str(request.query_params) if request.query_params else ""
        client_host = request.client.host if request.client else "unknown"
        
        start_time = time.time()

        logger.info(
            f"→ {method} {path}{f'?{query_params}' if query_params else ''} "
            f"from {client_host}"
        )
        
        try:
            response = await call_next(request)

            process_time = time.time() - start_time

            logger.info(
                f"← {method} {path} "
                f"Status: {response.status_code} "
                f"Duration: {process_time:.3f}s"
            )
            
            response.headers["X-Process-Time"] = str(process_time)

            return response

        except Exception as e:
            process_time = time.time() - start_time
            logger.exception(
                f"✗ {method} {path} "
                f"Error: {str(e)} "
                f"Duration: {process_time:.3f}s"
            )
            raise
