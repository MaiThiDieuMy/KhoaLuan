from __future__ import annotations

from io import BytesIO
from hashlib import sha256

from app.core.config import get_settings


class ObjectStoreError(RuntimeError):
    pass


class ObjectStore:
    """S3-compatible storage used for uploaded source files and pipeline exchange."""

    def __init__(self) -> None:
        settings = get_settings()
        try:
            import boto3
            from botocore.client import Config
        except ImportError as error:  # pragma: no cover - dependency issue is surfaced to callers
            raise ObjectStoreError("boto3 is not installed.") from error
        self.bucket = settings.s3_bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            aws_access_key_id=settings.s3_access_key,
            aws_secret_access_key=settings.s3_secret_key,
            config=Config(signature_version="s3v4"),
            use_ssl=settings.s3_secure,
        )

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception:
            try:
                self.client.create_bucket(Bucket=self.bucket)
            except Exception as error:
                raise ObjectStoreError("Unable to create or access the configured object bucket.") from error

    def put_bytes(self, object_path: str, content: bytes, content_type: str | None = None) -> None:
        self.ensure_bucket()
        arguments = {"Bucket": self.bucket, "Key": object_path, "Body": BytesIO(content)}
        if content_type:
            arguments["ContentType"] = content_type
        self.client.put_object(**arguments)

    def put_immutable_bytes(self, object_path: str, content: bytes, content_type: str | None = None) -> str:
        """Create a content snapshot once and reject a conflicting rewrite.

        Content-addressed paths make a conflict unlikely, but this explicit
        check prevents a retry or implementation bug from silently replacing
        evidence used by a later forecast-skill calculation.
        """

        digest = sha256(content).hexdigest()
        if self.exists(object_path):
            existing = self.get_bytes(object_path)
            if sha256(existing).hexdigest() != digest:
                raise ObjectStoreError(f"Immutable object conflict at '{object_path}'.")
            return digest
        self.put_bytes(object_path, content, content_type)
        return digest

    def exists(self, object_path: str) -> bool:
        """Return object presence without listing a bucket or downloading data."""
        try:
            self.client.head_object(Bucket=self.bucket, Key=object_path)
            return True
        except Exception as error:
            response = getattr(error, "response", {})
            code = str(response.get("Error", {}).get("Code", "")) if isinstance(response, dict) else ""
            if code in {"404", "NoSuchKey", "NotFound"}:
                return False
            raise ObjectStoreError(f"Unable to check object '{object_path}'.") from error

    def get_bytes(self, object_path: str) -> bytes:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=object_path)
            return response["Body"].read()
        except Exception as error:
            raise ObjectStoreError(f"Unable to read object '{object_path}'.") from error
