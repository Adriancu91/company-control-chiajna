import io
import tempfile
from typing import BinaryIO

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from app.core.config import Settings
from app.storage.base import StorageError, StoredObject, hashing_reader, validate_key


class S3Storage:
    """Any S3-compatible object storage (cloud provider, Garage, SeaweedFS...)."""

    name = "s3"

    def __init__(self, settings: Settings, client=None) -> None:
        if not settings.storage_s3_bucket:
            raise StorageError("CCC_STORAGE_S3_BUCKET not configured")
        self.bucket = settings.storage_s3_bucket
        self.max_bytes = settings.upload_max_bytes
        self.client = client or boto3.client(
            "s3",
            endpoint_url=settings.storage_s3_endpoint,
            region_name=settings.storage_s3_region,
            aws_access_key_id=settings.storage_s3_access_key,
            aws_secret_access_key=settings.storage_s3_secret_key,
            config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
        )

    def put(self, key: str, stream: BinaryIO, content_type: str) -> StoredObject:
        validate_key(key)
        if self.exists(key):
            raise StorageError("object already exists (write-once)")
        gen, size, digest = hashing_reader(stream, self.max_bytes)
        with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as buf:
            for chunk in gen():
                buf.write(chunk)
            buf.seek(0)
            try:
                self.client.upload_fileobj(
                    buf,
                    self.bucket,
                    key,
                    ExtraArgs={"ContentType": content_type, "Metadata": {"sha256": digest()}},
                )
            except (BotoCoreError, ClientError) as e:
                raise StorageError(f"upload failed: {e}") from e
        return StoredObject(key=key, size=size(), sha256=digest())

    def open(self, key: str) -> BinaryIO:
        validate_key(key)
        obj = self.client.get_object(Bucket=self.bucket, Key=key)
        return io.BytesIO(obj["Body"].read())

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    def healthy(self) -> bool:
        try:
            self.client.head_bucket(Bucket=self.bucket)
            return True
        except (BotoCoreError, ClientError):
            return False
