import logging
import os
from typing import Optional

import boto3
from botocore.exceptions import ClientError

from app.core.config import settings

logger = logging.getLogger("certverify")


class StorageService:
    def __init__(self):
        self.s3_client = None
        self.bucket_name = settings.S3_BUCKET
        default_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "uploads",
        )
        self.local_upload_dir = os.path.abspath(settings.UPLOAD_DIR or default_dir)
        os.makedirs(self.local_upload_dir, exist_ok=True)

        endpoint = (settings.S3_ENDPOINT or "").strip()
        disable_s3 = endpoint.lower() in {"", "none", "disabled", "local"}

        if not disable_s3:
            try:
                client_kwargs = {
                    "aws_access_key_id": settings.S3_ACCESS_KEY,
                    "aws_secret_access_key": settings.S3_SECRET_KEY,
                    "region_name": settings.S3_REGION or "us-east-1",
                }
                if endpoint.lower() != "aws":
                    client_kwargs["endpoint_url"] = endpoint
                logger.info(f"Initializing S3 storage client (endpoint={endpoint}, bucket={self.bucket_name})")
                self.s3_client = boto3.client("s3", **client_kwargs)
                try:
                    self.s3_client.head_bucket(Bucket=self.bucket_name)
                    logger.info(f"S3 bucket '{self.bucket_name}' verified.")
                except ClientError as e:
                    error_code = e.response.get("Error", {}).get("Code")
                    if error_code in ["404", "NoSuchBucket"]:
                        logger.info(f"S3 bucket '{self.bucket_name}' not found. Creating bucket...")
                        self.s3_client.create_bucket(Bucket=self.bucket_name)
                        logger.info(f"S3 bucket '{self.bucket_name}' created successfully.")
                    else:
                        raise e
            except Exception as e:
                logger.warning(f"Failed to initialize S3 storage, falling back to local storage: {e}")
                self.s3_client = None
        else:
            logger.info(f"Using persistent local file storage at '{self.local_upload_dir}'.")

    @property
    def active_backend(self) -> str:
        return "s3" if self.s3_client is not None else "local"

    def upload_file(self, file_content: bytes, filename: str, content_type: Optional[str] = None) -> str:
        """Upload file content and return the accessible URL or local path."""
        if self.s3_client:
            try:
                put_kwargs = {
                    "Bucket": self.bucket_name,
                    "Key": filename,
                    "Body": file_content,
                }
                if content_type:
                    put_kwargs["ContentType"] = content_type
                self.s3_client.put_object(**put_kwargs)
                if settings.S3_PUBLIC_URL:
                    return f"{settings.S3_PUBLIC_URL.rstrip('/')}/{filename}"
                endpoint = (settings.S3_ENDPOINT or "").rstrip("/")
                if "localhost" in endpoint or "minio" in endpoint:
                    return f"{endpoint}/{self.bucket_name}/{filename}"
                return f"https://{self.bucket_name}.s3.{settings.S3_REGION}.amazonaws.com/{filename}"
            except Exception as e:
                logger.error(f"S3 upload failed for '{filename}', falling back to local storage: {e}")

        local_path = os.path.join(self.local_upload_dir, filename)
        try:
            with open(local_path, "wb") as f:
                f.write(file_content)
            logger.info(f"Saved file locally to '{local_path}'")
            return f"/uploads/{filename}"
        except Exception as e:
            logger.error(f"Failed to save file locally: {e}")
            raise IOError(f"Could not save uploaded file: {e}")


storage_service = StorageService()
