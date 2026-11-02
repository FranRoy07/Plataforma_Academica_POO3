from storages.backends.s3boto3 import S3Boto3Storage
from botocore.config import Config


class MediaStorage(S3Boto3Storage):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault(
            "config",
            Config(
                signature_version="s3v4",
                s3={
                    "addressing_style": "path",
                    "payload_signing_enabled": True,
                },
            ),
        )
        super().__init__(*args, **kwargs)
        self.config = Config(
            signature_version="s3v4",
            s3={
                "addressing_style": "path",
                "payload_signing_enabled": True,
            },
        )
