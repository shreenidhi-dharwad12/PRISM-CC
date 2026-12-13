"""Object storage on the S3 API.

In the cloud this is Amazon S3 (credentials come from the EC2 instance profile, no keys
on disk). Locally the same code talks to a moto S3 server.
"""
from __future__ import annotations

import io

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from .settings import get_settings


class ObjectStore:
    def __init__(self, bucket: str | None = None, endpoint: str | None = None, region: str | None = None):
        s = get_settings()
        self.bucket = bucket or s.s3_bucket
        self.endpoint = endpoint if endpoint is not None else s.s3_endpoint
        self.client = boto3.client(
            "s3",
            endpoint_url=self.endpoint,
            region_name=region or s.s3_region,
            config=Config(retries={"max_attempts": 3, "mode": "standard"}, signature_version="s3v4"),
        )

    def uri(self, key: str) -> str:
        return f"s3://{self.bucket}/{key}"

    @staticmethod
    def key_of(uri: str) -> str:
        parts = uri.split("/", 3)
        if not uri.startswith("s3://") or len(parts) != 4 or not parts[2] or not parts[3]:
            raise ValueError("Invalid S3 URI")
        return parts[3]

    def ensure_bucket(self) -> None:
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError:
            self.client.create_bucket(Bucket=self.bucket)
            try:
                self.client.put_bucket_versioning(Bucket=self.bucket, VersioningConfiguration={"Status": "Enabled"})
            except ClientError:
                pass

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType=content_type,
                               ServerSideEncryption="AES256")
        return self.uri(key)

    def get_bytes(self, uri_or_key: str) -> bytes:
        key = self.key_of(uri_or_key) if uri_or_key.startswith("s3://") else uri_or_key
        buf = io.BytesIO()
        self.client.download_fileobj(self.bucket, key, buf)
        return buf.getvalue()

    def presign_get(self, uri_or_key: str, expires_s: int = 600, filename: str | None = None) -> str:
        key = self.key_of(uri_or_key) if uri_or_key.startswith("s3://") else uri_or_key
        params = {"Bucket": self.bucket, "Key": key}
        if filename:
            params["ResponseContentDisposition"] = f'attachment; filename="{filename}"'
        return self.client.generate_presigned_url("get_object", Params=params, ExpiresIn=expires_s)

    def ok(self) -> bool:
        try:
            self.client.head_bucket(Bucket=self.bucket)
            return True
        except Exception:
            return False
