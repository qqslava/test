"""Thin wrapper over any S3-compatible object storage (SeaweedFS locally, AWS/R2/etc. in prod).

boto3 is synchronous, so every call is pushed to a worker thread to keep the event loop free.
"""

import asyncio
import json
import logging
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from starlette.concurrency import run_in_threadpool

from app.config import get_settings

log = logging.getLogger(__name__)


class StorageError(Exception):
    pass


class Storage:
    def __init__(
        self, endpoint_url: str, access_key: str, secret_key: str, region: str, bucket: str
    ):
        self.bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            # Path-style URLs: http://host/bucket/key — what self-hosted S3 servers expect
            config=Config(signature_version="s3v4", s3={"addressing_style": "path"}),
        )

    async def ensure_bucket(self) -> None:
        def _ensure() -> None:
            try:
                self._client.head_bucket(Bucket=self.bucket)
            except ClientError as exc:
                if exc.response.get("Error", {}).get("Code") not in ("404", "NoSuchBucket"):
                    raise
                self._client.create_bucket(Bucket=self.bucket)
            self._make_publicly_readable()

        await self._call(_ensure)

    def _make_publicly_readable(self) -> None:
        """Product images are public: anyone may GET objects, nobody may list or write.

        Best effort — some S3 servers don't implement bucket policies and use their own
        config for anonymous access instead (SeaweedFS: infra/seaweedfs/s3.json).
        """
        policy = {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Effect": "Allow",
                    "Principal": "*",
                    "Action": ["s3:GetObject"],
                    "Resource": [f"arn:aws:s3:::{self.bucket}/*"],
                }
            ],
        }
        try:
            self._client.put_bucket_policy(Bucket=self.bucket, Policy=json.dumps(policy))
        except ClientError as exc:
            log.warning("Could not set public-read bucket policy: %s", exc)

    async def ping(self) -> None:
        await self._call(lambda: self._client.head_bucket(Bucket=self.bucket))

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        await self._call(
            lambda: self._client.put_object(
                Bucket=self.bucket, Key=key, Body=data, ContentType=content_type
            )
        )

    async def get(self, key: str) -> bytes:
        return await self._call(
            lambda: self._client.get_object(Bucket=self.bucket, Key=key)["Body"].read()
        )

    async def exists(self, key: str) -> bool:
        try:
            await self._call(lambda: self._client.head_object(Bucket=self.bucket, Key=key))
        except StorageError:
            return False
        return True

    async def delete(self, key: str) -> None:
        # S3 delete is idempotent: deleting a missing key is not an error
        await self._call(lambda: self._client.delete_object(Bucket=self.bucket, Key=key))

    async def _call(self, fn):
        try:
            return await run_in_threadpool(fn)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(str(exc)) from exc


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    return Storage(s.s3_endpoint_url, s.s3_access_key, s.s3_secret_key, s.s3_region, s.s3_bucket)


async def wait_for_storage(storage: Storage, attempts: int = 15, delay: float = 2.0) -> bool:
    """On startup the storage container may still be booting — retry for a while."""
    for attempt in range(1, attempts + 1):
        try:
            await storage.ensure_bucket()
            return True
        except StorageError as exc:
            log.warning("Storage not ready (attempt %d/%d): %s", attempt, attempts, exc)
            await asyncio.sleep(delay)
    log.error("Storage unavailable; image endpoints will fail until it is up")
    return False
