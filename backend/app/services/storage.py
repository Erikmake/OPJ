"""Almacenamiento de archivos: local (desarrollo/pruebas) o Cloudflare R2 (producción, API S3).

Los videos nunca pasan por el repositorio ni por la base de datos: solo se guarda su clave.
"""
from __future__ import annotations

import hashlib
import hmac
import shutil
import time
from pathlib import Path
from typing import Protocol
from urllib.parse import quote, urlencode

from app.config import get_settings


class Storage(Protocol):
    def put_file(self, key: str, path: Path, content_type: str = "video/mp4") -> None: ...
    def download_to(self, key: str, dest: Path) -> Path: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...
    def size(self, key: str) -> int | None: ...
    def presign_put(self, key: str, content_type: str, expires: int = 3600) -> str: ...
    def presign_get(self, key: str, expires: int = 3600) -> str: ...


def _sign(secret: str, method: str, key: str, exp: int) -> str:
    msg = f"{method}\n{key}\n{exp}".encode()
    return hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()


def verify_local_signature(method: str, key: str, exp: int, sig: str) -> bool:
    if exp < int(time.time()):
        return False
    expected = _sign(get_settings().url_signing_secret, method, key, exp)
    return hmac.compare_digest(expected, sig)


class LocalStorage:
    def __init__(self, root: str | Path, base_url: str, secret: str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.base_url = base_url.rstrip("/")
        self.secret = secret

    def path_for(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("clave fuera del almacenamiento")
        return p

    def put_file(self, key: str, path: Path, content_type: str = "video/mp4") -> None:
        dest = self.path_for(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)

    def put_bytes_stream(self, key: str, stream) -> int:
        dest = self.path_for(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open("wb") as fh:
            shutil.copyfileobj(stream, fh, length=1024 * 1024)
        return dest.stat().st_size

    def download_to(self, key: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.path_for(key), dest)
        return dest

    def delete(self, key: str) -> None:
        self.path_for(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self.path_for(key).exists()

    def size(self, key: str) -> int | None:
        p = self.path_for(key)
        return p.stat().st_size if p.exists() else None

    def _signed(self, method: str, key: str, expires: int) -> str:
        exp = int(time.time()) + expires
        sig = _sign(self.secret, method, key, exp)
        return f"{self.base_url}/api/media/{quote(key)}?" + urlencode({"exp": exp, "sig": sig})

    def presign_put(self, key: str, content_type: str, expires: int = 3600) -> str:
        return self._signed("PUT", key, expires)

    def presign_get(self, key: str, expires: int = 3600) -> str:
        return self._signed("GET", key, expires)


class R2Storage:
    """Cloudflare R2 mediante boto3 (compatible con S3). Sin costo de salida de datos."""

    def __init__(self, account_id: str, access_key: str, secret_key: str, bucket: str):
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=f"https://{account_id}.r2.cloudflarestorage.com",
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name="auto",
            config=Config(signature_version="s3v4", retries={"max_attempts": 5, "mode": "standard"}),
        )

    def put_file(self, key: str, path: Path, content_type: str = "video/mp4") -> None:
        self.client.upload_file(str(path), self.bucket, key, ExtraArgs={"ContentType": content_type})

    def download_to(self, key: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        self.client.download_file(self.bucket, key, str(dest))
        return dest

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def exists(self, key: str) -> bool:
        return self.size(key) is not None

    def size(self, key: str) -> int | None:
        from botocore.exceptions import ClientError

        try:
            return int(self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"])
        except ClientError:
            return None

    def presign_put(self, key: str, content_type: str, expires: int = 3600) -> str:
        return self.client.generate_presigned_url(
            "put_object",
            Params={"Bucket": self.bucket, "Key": key, "ContentType": content_type},
            ExpiresIn=expires,
        )

    def presign_get(self, key: str, expires: int = 3600) -> str:
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": self.bucket, "Key": key}, ExpiresIn=expires
        )


_storage: Storage | None = None


def get_storage() -> Storage:
    global _storage
    if _storage is None:
        s = get_settings()
        if s.storage_backend == "r2":
            missing = [n for n in ("r2_account_id", "r2_access_key_id", "r2_secret_access_key") if not getattr(s, n)]
            if missing:
                raise RuntimeError(f"Faltan secretos de R2: {', '.join(missing)}")
            _storage = R2Storage(s.r2_account_id, s.r2_access_key_id, s.r2_secret_access_key, s.r2_bucket)
        else:
            _storage = LocalStorage(s.local_storage_dir, s.public_base_url, s.url_signing_secret)
    return _storage


def reset_storage() -> None:
    global _storage
    _storage = None
