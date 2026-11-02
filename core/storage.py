from storages.backends.s3boto3 import S3Boto3Storage


class MediaStorage(S3Boto3Storage):
    signature_version = "s3v4"
    addressing_style = "path"
