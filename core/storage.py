import posixpath
import unicodedata
from uuid import uuid4

from django.core.exceptions import SuspiciousFileOperation
from django.core.files.utils import validate_file_name
from storages.backends.s3boto3 import S3Boto3Storage


class SupabaseS3Storage(S3Boto3Storage):
    """Genera claves ASCII únicas sin consultar HeadObject antes de cada carga."""

    def get_available_name(self, name, max_length=None):
        name = posixpath.normpath(str(name).replace("\\", "/"))
        validate_file_name(name, allow_relative_path=True)
        directory, filename = posixpath.split(name)
        file_root, file_ext = posixpath.splitext(filename)
        file_root = (
            unicodedata.normalize("NFKD", file_root)
            .encode("ascii", "ignore")
            .decode("ascii")
        )
        filename = f"{file_root or 'archivo'}{file_ext}"
        unique_directory = posixpath.join(directory, uuid4().hex)
        unique_name = posixpath.join(unique_directory, filename)
        if max_length is not None and len(unique_name) > max_length:
            file_root, file_ext = posixpath.splitext(filename)
            file_root = file_root[: -(len(unique_name) - max_length)]
            if not file_root:
                raise SuspiciousFileOperation(
                    f'Storage cannot fit the filename "{unique_name}" '
                    f"within the maximum length of {max_length}."
                )
            unique_name = posixpath.join(
                unique_directory, f"{file_root}{file_ext}"
            )
        validate_file_name(unique_name, allow_relative_path=True)
        return unique_name
