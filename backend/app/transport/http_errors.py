"""Explicit HTTP catalog for Familyinator application failures."""

from __future__ import annotations

from inator_backend_kit.http_errors import ApplicationErrorHttpSpec

# The application's own failure codes and the HTTP answer of each. Empty until
# the first domain route raises one.
APPLICATION_ERROR_CATALOG: dict[str, ApplicationErrorHttpSpec] = {}


__all__ = ["APPLICATION_ERROR_CATALOG"]
