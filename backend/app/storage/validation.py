"""Upload validation by real content (magic bytes), not by the client's file name."""

ALLOWED: dict[str, tuple[str, str]] = {
    # detected type -> (mime, extension)
    "jpeg": ("image/jpeg", "jpg"),
    "png": ("image/png", "png"),
    "heic": ("image/heic", "heic"),
    "pdf": ("application/pdf", "pdf"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
}


def detect_type(head: bytes) -> str | None:
    if head.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"%PDF-"):
        return "pdf"
    if (
        len(head) >= 12
        and head[4:8] == b"ftyp"
        and head[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"hevc")
    ):
        return "heic"
    if head.startswith(b"PK\x03\x04") and b"[Content_Types].xml" in head[:2048]:
        return "xlsx"
    if head.startswith(b"PK\x03\x04") and b"xl/" in head[:4096]:
        return "xlsx"
    return None
