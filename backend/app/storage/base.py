"""Portable file storage. Business code depends only on StorageBackend."""

import hashlib
import re
import uuid
from dataclasses import dataclass
from typing import BinaryIO, Protocol

from app.core.config import Settings

CHUNK = 1024 * 1024
_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9/_.-]{0,200}$")


@dataclass
class StoredObject:
    key: str
    size: int
    sha256: str


class StorageError(Exception):
    pass


class StorageBackend(Protocol):
    name: str

    def put(self, key: str, stream: BinaryIO, content_type: str) -> StoredObject: ...

    def open(self, key: str) -> BinaryIO: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...

    def healthy(self) -> bool: ...


def validate_key(key: str) -> str:
    if not _KEY_RE.match(key) or ".." in key or key.startswith("/"):
        raise StorageError(f"invalid storage key: {key!r}")
    return key


def new_key(prefix: str, extension: str) -> str:
    """Server-generated key; the client's file name is never used as a path."""
    ext = re.sub(r"[^a-z0-9]", "", extension.lower())[:8]
    return validate_key(f"{prefix}/{uuid.uuid4().hex}{'.' + ext if ext else ''}")


def hashing_reader(stream: BinaryIO, max_bytes: int):
    """Yield chunks while computing size and sha256; abort if max_bytes is exceeded."""
    h = hashlib.sha256()
    size = 0

    def gen():
        nonlocal size
        while True:
            chunk = stream.read(CHUNK)
            if not chunk:
                break
            size += len(chunk)
            if size > max_bytes:
                raise StorageError("file too large")
            h.update(chunk)
            yield chunk

    return gen, (lambda: size), (lambda: h.hexdigest())


def get_storage(settings: Settings) -> StorageBackend:
    if settings.storage_backend == "s3":
        from app.storage.s3 import S3Storage

        return S3Storage(settings)
    from app.storage.local import LocalFileStorage

    return LocalFileStorage(settings.storage_local_path, settings.upload_max_bytes)
