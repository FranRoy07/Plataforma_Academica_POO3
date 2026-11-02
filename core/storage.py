import posixpath
from uuid import uuid4

from storages.backends.s3boto3 import S3Boto3Storage
from storages.utils import clean_name, get_available_overwrite_name


class SupabaseS3Storage(S3Boto3Storage):
    """Genera claves únicas sin consultar HeadObject antes de cada carga."""

    def get_available_name(self, name, max_length=None):
        name = clean_name(name)
        directory, filename = posixpath.split(name)
        unique_directory = posixpath.join(directory, uuid4().hex)
        unique_name = posixpath.join(unique_directory, filename)
        return get_available_overwrite_name(unique_name, max_length)
