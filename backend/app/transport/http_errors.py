"""Explicit HTTP catalog for Familyinator application failures."""

from __future__ import annotations

from inator_backend_kit.disk_space import INSUFFICIENT_STORAGE
from inator_backend_kit.errors import ErrorKind
from inator_backend_kit.http_errors import ApplicationErrorHttpSpec, application_error_http_spec

from app.application import errors

# The application's own failure codes and the HTTP answer of each.
APPLICATION_ERROR_CATALOG: dict[str, ApplicationErrorHttpSpec] = {
    **{code: application_error_http_spec(ErrorKind.NOT_FOUND) for code in errors.NOT_FOUND_ERRORS},
    **{code: application_error_http_spec(ErrorKind.CONFLICT) for code in errors.CONFLICT_ERRORS},
    **{
        code: application_error_http_spec(ErrorKind.INVALID_INPUT, status_code=422)
        for code in errors.INPUT_ERRORS
    },
    **{
        code: application_error_http_spec(ErrorKind.INVALID_INPUT, status_code=413)
        for code in errors.TOO_LARGE_ERRORS
    },
    **{
        code: application_error_http_spec(ErrorKind.INVALID_INPUT, status_code=415)
        for code in errors.MEDIA_TYPE_ERRORS
    },
    # The kit's DiskSpaceGuard raises it while the file store is below its reserve.
    INSUFFICIENT_STORAGE: application_error_http_spec(ErrorKind.INSUFFICIENT_STORAGE),
}


__all__ = ["APPLICATION_ERROR_CATALOG"]
