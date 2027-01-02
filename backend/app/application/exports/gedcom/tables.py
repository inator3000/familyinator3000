"""The export's names and tables: versions, the product, tag and word maps."""

from __future__ import annotations

import re
from uuid import UUID

VERSIONS = ("7.0", "5.5.1")
PRODUCT = "FAMILYINATOR3000"
PRODUCT_NAME = "Familyinator3000"
PRODUCT_VERSION = "0.1.0"
# Where HEAD.SCHMA says each of the tags below is described: the public reference page, one
# section per tag (#_stat, ...). Files exported before named the same sections on the
# project's Gitea; the import reads a tag's lines whatever address its schema gives.
EXTENSION_URI = "https://family.inator3000.app/reference/gedcom-extensions#"
# The extension tags the 7.0 writer itself uses (``docs/reference/gedcom-extensions.md``).
EXTENSION_TAGS = (
    "_ABBR", "_DATE", "_FAM_CROP", "_FREL", "_KIND", "_LIVING", "_MILT", "_MREL", "_PATR", "_PLAC",
    "_PRIM", "_RUFNAME", "_SEPR", "_SOUR", "_STAT", "_TYPE", "_URL", "_VALUE",
)  # fmt: skip

SEX = {"male": "M", "female": "F", "other": "X", "unknown": "U"}
QUALITY = {"primary": "3", "secondary": "2", "questionable": "1", "unreliable": "0"}
INDIVIDUAL_TAGS = {
    "birth": "BIRT",
    "baptism": "BAPM",
    "death": "DEAT",
    "burial": "BURI",
    "cremation": "CREM",
    "residence": "RESI",
    "occupation": "OCCU",
    "education": "EDUC",
    "emigration": "EMIG",
    "immigration": "IMMI",
    "census": "CENS",
    "military_service": "_MILT",
}
FAMILY_TAGS = {
    "marriage": "MARR",
    "divorce": "DIV",
    "engagement": "ENGA",
    "annulment": "ANUL",
    "separation": "_SEPR",
}
# Types written as ``EVEN`` + ``TYPE`` (the import reads them back).
EVEN_WORDS = {"move": "Move"}
ROLE_V7 = {"godparent": "GODP", "witness": "WITN", "officiant": "OFFICIATOR"}
ROLE_WORDS = {
    "godparent": "Godparent",
    "witness": "Witness",
    "officiant": "Officiant",
    "informant": "Informant",
    "principal": "Principal",
    "other": "Other",
}
PEDIGREE_V7 = {"birth": "BIRTH", "adopted": "ADOPTED", "foster": "FOSTER"}
PEDIGREE_WORDS = {
    "birth": "Birth",
    "adopted": "Adopted",
    "foster": "Foster",
    "unknown": "Unknown",
}
NAME_TYPE_V7 = {"married": "MARRIED", "also_known_as": "AKA"}
NAME_TYPE_551 = {"married": "married", "also_known_as": "aka", "religious": "religious"}
PLACE_FORM_WORDS = {
    "country": "Country",
    "region": "Region",
    "district": "District",
    "settlement": "City",
    "parish": "Parish",
    "building": "Building",
    "cemetery": "Cemetery",
    "other": "Place",
}
FORM_WORDS = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
    "image/tiff": "tif",
    "image/heic": "heic",
    "image/avif": "avif",
    "application/pdf": "pdf",
    "text/plain": "txt",
}
FORM_TYPES = {word: media_type for media_type, word in FORM_WORDS.items()} | {
    "jpeg": "image/jpeg",
    "tiff": "image/tiff",
    "text": "text/plain",
}
_V7_XREF = re.compile(r"^@[A-Z0-9_]{1,20}@$")
_V551_XREF = re.compile(r"^@[A-Za-z0-9_]{1,20}@$")
_V7_TAG = re.compile(r"^_?[A-Z0-9_]+$")
_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:(?!\\)")
_DRIVE = re.compile(r"^[A-Za-z]:[\\/]")
NO_PART = UUID(int=0)
_CALENDAR_ESCAPE = re.compile(r"(@#D[A-Z ]+@)")
# A DATE line is ``n DATE <payload>``: the payload leaves room for the level.
_DATE_PAYLOAD = 240
_URL_SAFE = "/%?#[]@!$&'()*+,;=:~"
