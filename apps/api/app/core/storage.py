"""Private object storage for uploaded documents.

`local` writes to disk (development only; refused in production by config validation).
`s3` uses any S3-compatible service (AWS, MinIO, ArvanCloud, Liara, ...) via boto3.
Files are never served publicly: downloads go through the API after an access check.
"""

from __future__ import annotations

import hashlib
import os
import re
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Protocol

from app.core.config import get_settings
from app.core.errors import AppError

# Signature-based type detection: the client-supplied Content-Type is ignored.
_SIGNATURES: list[tuple[bytes, str, str]] = [
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
]


@dataclass(frozen=True)
class StoredFile:
    key: str
    content_type: str
    size: int
    sha256: str
    file_name: str


class Storage(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...


class LocalStorage:
    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise AppError("Invalid storage key", code="invalid_key", status_code=400)
        return p

    def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, p)

    def get(self, key: str) -> bytes:
        try:
            return self._path(key).read_bytes()
        except FileNotFoundError as exc:
            raise AppError("File not found", code="not_found", status_code=404) from exc

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)


class S3Storage:
    def __init__(self) -> None:
        import boto3  # noqa: PLC0415  (optional heavy import)

        s = get_settings()
        self.bucket = s.s3_bucket
        self.client: Any = boto3.client(
            "s3",
            endpoint_url=s.s3_endpoint_url,
            region_name=s.s3_region,
            aws_access_key_id=s.s3_access_key.get_secret_value() if s.s3_access_key else None,
            aws_secret_access_key=s.s3_secret_key.get_secret_value() if s.s3_secret_key else None,
        )

    def put(self, key: str, data: bytes, content_type: str) -> None:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
            ServerSideEncryption="AES256",
        )

    def get(self, key: str) -> bytes:
        obj = self.client.get_object(Bucket=self.bucket, Key=key)
        return bytes(obj["Body"].read())

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)


_override: Storage | None = None


@lru_cache
def _default_storage() -> Storage:
    s = get_settings()
    if s.storage_backend == "s3":
        return S3Storage()
    return LocalStorage(s.storage_local_path)


def get_storage() -> Storage:
    return _override or _default_storage()


def set_storage(storage: Storage | None) -> None:
    global _override  # noqa: PLW0603
    _override = storage


def sniff(data: bytes) -> tuple[str, str]:
    for sig, ctype, ext in _SIGNATURES:
        if data.startswith(sig):
            return ctype, ext
    raise AppError(
        "Only PDF, PNG and JPEG files are accepted",
        code="unsupported_file_type",
        status_code=415,
    )


def safe_name(name: str | None) -> str:
    base = os.path.basename(name or "document")
    base = re.sub(r"[^\w.\- ()؀-ۿ]", "_", base).strip(" .") or "document"
    return base[:200]


def store_upload(prefix: str, data: bytes, original_name: str | None) -> StoredFile:
    limit = get_settings().max_upload_bytes
    if not data:
        raise AppError("Empty file", code="empty_file", status_code=422)
    if len(data) > limit:
        raise AppError(
            "File is too large",
            code="file_too_large",
            status_code=413,
            details={"max_bytes": limit},
        )
    ctype, ext = sniff(data)
    key = f"{prefix}/{uuid.uuid4().hex}.{ext}"
    get_storage().put(key, data, ctype)
    return StoredFile(
        key=key,
        content_type=ctype,
        size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        file_name=safe_name(original_name),
    )
