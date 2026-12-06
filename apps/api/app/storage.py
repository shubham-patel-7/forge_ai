"""S3-compatible object storage (MinIO locally). Used for data exports."""

from functools import lru_cache
from typing import Any

import boto3
from botocore.client import Config
from botocore.exceptions import ClientError

from app.config import get_settings


@lru_cache
def _client() -> Any:
    settings = get_settings()
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint_url,
        region_name=settings.s3_region,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
    )


def _ensure_bucket() -> None:
    """Create the bucket in local and test runs. Deployed buckets are provisioned, not created."""
    settings = get_settings()
    try:
        _client().head_bucket(Bucket=settings.s3_bucket)
    except ClientError:
        if settings.environment not in ("local", "test"):
            raise
        _client().create_bucket(Bucket=settings.s3_bucket)


def put_object(key: str, body: bytes, content_type: str) -> None:
    _ensure_bucket()
    _client().put_object(
        Bucket=get_settings().s3_bucket, Key=key, Body=body, ContentType=content_type
    )


def signed_download_url(key: str) -> str:
    settings = get_settings()
    url: str = _client().generate_presigned_url(
        "get_object",
        Params={"Bucket": settings.s3_bucket, "Key": key},
        ExpiresIn=settings.export_url_ttl_s,
    )
    return url


def delete_prefix(prefix: str) -> int:
    """Delete every object under a prefix. Returns how many were removed."""
    settings = get_settings()
    try:
        listing = _client().list_objects_v2(Bucket=settings.s3_bucket, Prefix=prefix)
    except ClientError:
        return 0
    keys = [{"Key": item["Key"]} for item in listing.get("Contents", [])]
    if keys:
        _client().delete_objects(Bucket=settings.s3_bucket, Delete={"Objects": keys})
    return len(keys)
