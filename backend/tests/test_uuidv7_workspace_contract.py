from uuid import UUID

from db.models import User


def test_uuid_defaults_generate_rfc_9562_version_7_ids():
    generated = User.__table__.c.id.default.arg(None)
    assert isinstance(generated, UUID)
    assert generated.version == 7
