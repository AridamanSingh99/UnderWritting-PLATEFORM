"""MinIO document store: S3-compatible object storage, self-hosted and open source.

Uses the official 'minio' Python client, imported only when the store is created, so mock mode
never needs the package. The store returns object keys, never URLs.
"""

from __future__ import annotations

import io
from typing import Any

from backend.core.errors import StorageError
from backend.core.logging_utils import get_logger

logger = get_logger("storage.minio")


class MinioDocumentStore:
    """Implements the DocumentStore protocol using one MinIO bucket."""

    def __init__(
        self,
        *,
        endpoint: str,
        access_key: str,
        secret_key: str,
        bucket: str,
        secure: bool = False,
        client: Any | None = None,
    ) -> None:
        if client is None:
            from minio import Minio  # imported lazily so mock mode never needs it

            client = Minio(endpoint, access_key=access_key, secret_key=secret_key, secure=secure)
        self._client = client
        self._bucket = bucket
        self._ensure_bucket()

    def _ensure_bucket(self) -> None:
        try:
            if not self._client.bucket_exists(self._bucket):
                self._client.make_bucket(self._bucket)
        except Exception as exc:
            logger.error("minio_bucket_check_failed error=%s", type(exc).__name__)
            raise StorageError("Document storage is unavailable. Try again later.") from exc

    def put_document(self, key: str, data: bytes, content_type: str, metadata: dict[str, str]) -> str:
        try:
            self._client.put_object(
                self._bucket,
                key,
                io.BytesIO(data),
                length=len(data),
                content_type=content_type,
                metadata=metadata,
            )
        except Exception as exc:
            logger.error("minio_put_failed error=%s", type(exc).__name__)
            raise StorageError("Document storage is unavailable. Try again later.") from exc
        return key

    def get_document(self, key: str) -> bytes:
        response = None
        try:
            response = self._client.get_object(self._bucket, key)
            return response.read()
        except Exception as exc:
            logger.error("minio_get_failed error=%s", type(exc).__name__)
            raise StorageError("Stored document could not be retrieved.") from exc
        finally:
            if response is not None:
                response.close()
                response.release_conn()

    def delete_document(self, key: str) -> None:
        try:
            self._client.remove_object(self._bucket, key)
        except Exception as exc:
            logger.error("minio_delete_failed error=%s", type(exc).__name__)
            raise StorageError("Stored document could not be removed.") from exc