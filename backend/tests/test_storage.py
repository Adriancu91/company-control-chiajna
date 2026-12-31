import io

import pytest

from app.core.config import Settings
from app.storage.base import StorageError, new_key, validate_key
from app.storage.local import LocalFileStorage
from app.storage.s3 import S3Storage
from app.storage.validation import detect_type

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100


def test_local_put_open_and_hash(tmp_path):
    st = LocalFileStorage(str(tmp_path), 1024 * 1024)
    obj = st.put("transports/a.jpg", io.BytesIO(JPEG), "image/jpeg")
    import hashlib

    assert obj.sha256 == hashlib.sha256(JPEG).hexdigest() and obj.size == len(JPEG)
    with st.open("transports/a.jpg") as f:
        assert f.read() == JPEG
    assert st.exists("transports/a.jpg") and st.healthy()


def test_local_is_write_once(tmp_path):
    st = LocalFileStorage(str(tmp_path), 1024)
    st.put("x/a.bin", io.BytesIO(b"1"), "application/octet-stream")
    with pytest.raises(StorageError):
        st.put("x/a.bin", io.BytesIO(b"2"), "application/octet-stream")
    with st.open("x/a.bin") as f:
        assert f.read() == b"1"  # original preserved


def test_local_size_limit_leaves_no_partial_file(tmp_path):
    st = LocalFileStorage(str(tmp_path), 10)
    with pytest.raises(StorageError):
        st.put("x/big.bin", io.BytesIO(b"0" * 100), "application/octet-stream")
    assert not st.exists("x/big.bin")
    assert not list(tmp_path.rglob("*.part"))


@pytest.mark.parametrize("key", ["../etc/passwd", "/abs/path", "a/../../b", "A/Upper", ""])
def test_unsafe_keys_rejected(key):
    with pytest.raises(StorageError):
        validate_key(key)


def test_new_key_ignores_client_filename():
    k = new_key("seals", "JPG; rm -rf /")
    assert k.startswith("seals/") and k.endswith(".jpgrmrf") is False or ";" not in k
    assert ".." not in k and " " not in k


@pytest.mark.parametrize(
    "head,kind",
    [
        (JPEG, "jpeg"),
        (b"\x89PNG\r\n\x1a\n" + b"0" * 10, "png"),
        (b"%PDF-1.7\n", "pdf"),
        (b"\x00\x00\x00\x18ftypheic" + b"0" * 10, "heic"),
        (b"PK\x03\x04" + b"0" * 20 + b"[Content_Types].xml" + b"xl/workbook.xml", "xlsx"),
        (b"MZ\x90\x00 executable", None),
        (b"<html><script>", None),
    ],
)
def test_detect_type_by_magic_bytes(head, kind):
    assert detect_type(head) == kind


class FakeS3:
    def __init__(self):
        self.objects: dict[str, bytes] = {}

    def upload_fileobj(self, f, bucket, key, ExtraArgs=None):  # noqa: N803
        self.objects[key] = f.read()

    def head_object(self, Bucket, Key):  # noqa: N803
        from botocore.exceptions import ClientError

        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "404"}}, "HeadObject")
        return {}

    def get_object(self, Bucket, Key):  # noqa: N803
        return {"Body": io.BytesIO(self.objects[Key])}

    def head_bucket(self, Bucket):  # noqa: N803
        return {}


def test_s3_backend_same_contract():
    s = Settings(storage_backend="s3", storage_s3_bucket="test-bucket")
    st = S3Storage(s, client=FakeS3())
    obj = st.put("seals/a.jpg", io.BytesIO(JPEG), "image/jpeg")
    assert obj.size == len(JPEG) and st.exists("seals/a.jpg")
    assert st.open("seals/a.jpg").read() == JPEG
    with pytest.raises(StorageError):
        st.put("seals/a.jpg", io.BytesIO(JPEG), "image/jpeg")
