"""The whole archive as GEDCOM 7.0 or 5.5.1, or as GEDZIP with its files.

Every person, family, source, repository and media item becomes a record,
with what the archive knows about it and every line an import kept on it
(``gedcom_records``) written back where it came from. Pointers are stable
per archive: a record keeps the xref it was imported with when that is free
and valid for the version, and the rest are numbered after them in the
order they were made, so exporting the same archive twice gives the same
file. Places are written as the jurisdiction they had on the event's date.

The 7.0 file keeps to the 7.0 structure rules (``check``): a kept line whose
standard tag 7.0 does not allow where it stands (``RIN``, a 5.5.1 ``QUAY``
value the archive could not read) is written as an extension tag
(``_RIN``); the 5.5.1 file writes kept lines as they were. Facts GEDCOM has
no structure for travel as extension tags the import reads back:
``_LIVING``, ``_PRIM``, ``_CROP`` and ``_PHRASE`` (5.5.1), ``_STAT``, ``_TYPE`` (source
kind), ``_ABBR`` (repository short name), ``_KIND`` / ``_DATE`` / ``_PLAC``
(media), ``_SOUR`` (a citation of a child link in 7.0), ``_MILT``, ``_SEPR``,
``_RUFNAME`` (a name's Goes by).
The 7.0 file documents each extension tag it writes itself in ``HEAD.SCHMA``
(``EXTENSION_TAGS``, described in ``docs/reference/gedcom-extensions.md``); a kept line's
tag from another program stays undocumented, as it came.

The package: ``tables``, ``snapshot`` (``load``), ``xrefs``, ``base`` (what every part
shares), ``events``, ``names``, ``records``, ``zip`` (media files and GEDZIP paths) and
``exporter``, which writes the whole file. Callers use the names below.
"""

from app.application.exports.gedcom.exporter import Exporter
from app.application.exports.gedcom.snapshot import Snapshot, load
from app.application.exports.gedcom.tables import EXTENSION_TAGS, NO_PART, VERSIONS
from app.application.exports.gedcom.zip import zip_name

__all__ = ["EXTENSION_TAGS", "NO_PART", "VERSIONS", "Exporter", "Snapshot", "load", "zip_name"]
