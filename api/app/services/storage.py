import os
import logging
from typing import Optional
import boto3
from botocore.exceptions import ClientError
from app.core.config import settings

logger = logging.getLogger("certverify")

class StorageService:
    def __init__(self):
        self.s3_client = None
        self.bucket_name = settings.S3_BUCKET
        self.local_upload_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "uploads"
        )
        
        # Try to initialize S3 client
        try:
            # Only attempt if endpoint is configured
            if settings.S3_ENDPOINT:
                logger.info(f"Initializing S3 client with endpoint: {settings.S3_ENDPOINT}")
                self.s3_client = boto3.client(
                    "s3",
                    endpoint_url=settings.S3_ENDPOINT,
                    aws_access_key_id=settings.S3_ACCESS_KEY,
                    aws_secret_access_key=settings.S3_SECRET_KEY,
                    region_name="us-east-1"  # dummy region for MinIO
                )
                # Verify bucket exists, create if not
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
            else:
                logger.warning("S3_ENDPOINT not configured. Falling back to local storage.")
        except Exception as e:
            logger.warning(f"Failed to initialize S3 storage, falling back to local storage: {e}")
            self.s3_client = None

        # Ensure local upload directory exists just in case
        os.makedirs(self.local_upload_dir, exist_ok=True)

    def upload_file(self, file_content: bytes, filename: str) -> str:
        """
        Upload file content and return the accessible URL or file path.
        """
        if self.s3_client:
            try:
                # Upload to S3/MinIO
                self.s3_client.put_object(
                    Bucket=self.bucket_name,
                    Key=filename,
                    Body=file_content
                )
                # Construct storage URL
                # For local MinIO, return endpoint/bucket/filename, otherwise standard S3 format
                if "localhost" in settings.S3_ENDPOINT or "minio" in settings.S3_ENDPOINT:
                    return f"{settings.S3_ENDPOINT}/{self.bucket_name}/{filename}"
                return f"https://{self.bucket_name}.s3.amazonaws.com/{filename}"
            except Exception as e:
                logger.error(f"S3 upload failed for '{filename}', falling back to local storage: {e}")

        # Local fallback
        local_path = os.path.join(self.local_upload_dir, filename)
        try:
            with open(local_path, "wb") as f:
                f.write(file_content)
            logger.info(f"Saved file locally to '{local_path}'")
            # Return relative path served by FastAPI static files
            return f"/uploads/{filename}"
        except Exception as e:
            logger.error(f"Failed to save file locally: {e}")
            raise IOError(f"Could not save uploaded file: {e}")

storage_service = StorageService()
