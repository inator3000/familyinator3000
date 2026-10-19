"""Every application error Familyinator raises has an HTTP answer, not a 500."""

from inator_backend_kit.error_catalog_testing import assert_application_error_catalog_complete

from app.transport.http_errors import APPLICATION_ERROR_CATALOG


def test_every_raised_application_error_has_an_http_answer() -> None:
    assert_application_error_catalog_complete("app", APPLICATION_ERROR_CATALOG)
