# Export

You can export the whole archive as a GEDCOM file, with or without its
photos, for use in another family tree program. To save an image of the tree
instead, see [Export an image](./tree#export-an-image).

<ExampleSwitch />

<Shot name="desktop-export" alt="Export GEDCOM" />

## Export the archive

Go to **Settings → Archive → Export GEDCOM** and select **Download**.

| Option | Choices |
| --- | --- |
| **Version** | GEDCOM 7.0, or 5.5.1 for older programs |
| **Include photos and scans** | Off: a single `.ged` file (UTF-8). On: a GEDZIP (`.gdz`, 7.0) or a ZIP with a `media/` folder (5.5.1) |
| **Keep photo locations** | Off by default: location data is removed from photos in the ZIP. On: location data is kept |

Exporting an archive with 5 000 people takes about a second. Scripts can do
the same with `GET /api/export/gedcom` ([API tokens](../administration/api-tokens)).

## What is exported

- Names with their types, scripts, patronymics and "Goes by" names.
- Dates with their calendars and date phrases; places with the name valid
  on each date.
- Sources, repositories and citations with quality and text.
- Photos with each person's marked area and the portrait.
- The preferred claim first, and events in the same order as on the
  person's page.
- All lines from other programs that were kept during import, written back
  in their original position.

Record pointers (IDs) stay the same between exports: an imported record
keeps its original pointer if it is not already in use. Data that has no
standard GEDCOM tag is written with
[Familyinator's extension tags](../reference/gedcom-extensions).

A round trip (import → export → import) produces the same archive for the
Family Tree Builder, Gramps and GEDCOM 7 files used in the project's tests.

## Photo locations

The ZIP file is meant to leave your server, so by default location data is
removed from its photos. In each JPEG, PNG, WebP or AVIF copy, the following
is removed without changing the pixels or other metadata:

- the EXIF GPS block;
- the XMP and IPTC location fields (city, state, country, location);
- the location of the video in a phone's motion photo.

A photo whose location cannot be removed is left out of the ZIP. There are two
possible reasons:

- the location is in a part of the file that cannot be changed safely, for
  example a comment, a signed C2PA block or data after the picture;
- the metadata is damaged, so a location in it cannot be ruled out.

After you select **Download**, Familyinator checks the photos first and lists
the ones that would be left out, with the reason. Select **Download without
them** to continue, or **Back** to change the options: **Keep photo
locations** includes them. Checking a large archive for the first time can
take a few minutes; the dialog shows the progress.

If an original file is unavailable, for example after an incomplete restore,
it stays out even with **Keep photo locations** on. Restore the original
before exporting for a complete copy.

The ZIP file comment reports skipped files, including ones that disappeared
after the check. Very long lists are shortened. The GEDCOM records are kept,
so these files are listed as missing when you import the export.

The originals stored in the archive are never modified.

## An export is not a backup

Importing an export again restores the people, families, events, sources and
photos, but not the accounts, members, settings, name forms or the place
hierarchy. To back up the archive, back up the database, the photo
directory, the `data-secrets` volume and `.env`: [Backup and restore](../install/backup-and-restore).
