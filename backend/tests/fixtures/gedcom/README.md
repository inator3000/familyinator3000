Hand-written GEDCOM files for the import and export tests.

- `seven.ged`: GEDCOM 7.0 (UTF-8): TRAN names, JULIAN and phrase dates, ASSO roles, CROP, SNOTE, EXID / UID, a declared extension tag, PEDI OTHER with a phrase.
- `gramps-ansel.ged.txt`: a Gramps-style GEDCOM 5.5.1 file, written here in UTF-8; the tests encode it in ANSEL (`tests.gedcom_support.ansel_bytes`), so the combining marks come before their letters as in the real thing.

The official GEDCOM 7 test files (gedcom.io/testfiles) are not committed: their repository carries no licence.
