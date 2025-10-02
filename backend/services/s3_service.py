"""S3 service using aioboto3 with a safe local fallback.

Provides:
- upload_file(bytes, key) -> dict: {success, s3_key, bucket, uploaded_at, storage_path}
- health_check()

If AWS credentials are available, an S3 put_object is performed. Otherwise,
files are written to a local path under `backend/local_s3/`.
"""

import os
from pathlib import Path
from typing import Dict
from datetime import datetime

import aioboto3

LOCAL_STORE = Path(__file__).parent.parent.joinpath('local_s3')
LOCAL_STORE.mkdir(parents=True, exist_ok=True)


class S3Service:
    def __init__(self):
        from core.config import get_settings

        settings = get_settings()
        self.bucket = os.getenv('S3_BUCKET_NAME') or settings.s3_bucket_name
        self._use_aws = bool(os.getenv('AWS_ACCESS_KEY_ID') or os.getenv('AWS_PROFILE') or os.getenv('AWS_DEFAULT_REGION') or settings.aws_region)

    async def health_check(self) -> Dict:
        if not self._use_aws:
            return {"success": True, "message": "local s3 fallback", "path": str(LOCAL_STORE)}

        try:
            session = aioboto3.Session()
            async with session.client('s3') as client:
                await client.head_bucket(Bucket=self.bucket)
            return {"success": True, "message": "s3 reachable", "bucket": self.bucket}
        except Exception as e:
            return {"success": False, "error": str(e)}

    async def upload_file(self, file_bytes: bytes, key: str) -> Dict:
        if not self._use_aws:
            dest = LOCAL_STORE.joinpath(key)
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(dest, 'wb') as f:
                f.write(file_bytes)

            return {
                "success": True,
                "s3_key": key,
                "storage_path": str(dest),
                "bucket": self.bucket,
                "uploaded_at": datetime.utcnow().isoformat()
            }

        session = aioboto3.Session()
        async with session.client('s3') as client:
            await client.put_object(Bucket=self.bucket, Key=key, Body=file_bytes)

        return {
            "success": True,
            "s3_key": key,
            "bucket": self.bucket,
            "uploaded_at": datetime.utcnow().isoformat()
        }
