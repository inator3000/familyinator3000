# Export

Take the whole archive to another family tree program as a GEDCOM file, with
or without its photos. To save a picture of the tree instead, see
[Export an image](./tree#export-an-image).

![Export GEDCOM](/screenshots/desktop-export.webp){.shot}

## Export the archive

**Settings → Archive → Export GEDCOM**, then **Download**.

| Option | Choices |
| --- | --- |
| **Version** | GEDCOM 7.0, or 5.5.1 for older programs |
| **Include photos and scans** | Off: one `.ged` file (UTF-8). On: a GEDZIP (`.gdz`, 7.0) or a ZIP with a `media/` folder (5.5.1) |
| **Keep photo locations** | Off by default: photos in the ZIP don't say where they were taken. On: they keep it |

A 5 000-person archive exports in about a second. Scripts can do the same
with `GET /api/export/gedcom` ([API tokens](../administration/api-tokens)).

## What goes in

- Names with their types, scripts, patronymics and "Goes by".
- Dates with their calendars and phrases; places as named on each date.
- Sources, repositories and citations with quality and text.
- Photos with each person's region and the portrait.
- The preferred claim first, and events in the page's order.
- Every line an import kept from another program, written back where it
  came from.

Pointers stay the same from one export to the next: an imported record keeps
its own when it is free. What GEDCOM has no tag for is written with
[our extension tags](../reference/gedcom-extensions).

Round trips, import → export → import, give the same archive for the
Family Tree Builder, Gramps and GEDCOM 7 files the project tests with.

## Photo locations

The ZIP leaves your server, so by default its photos lose where they were
taken. Each JPEG, PNG, WebP or AVIF copy has these taken out, in place,
without touching its pixels or other metadata:

- the EXIF GPS block;
- the XMP and IPTC location fields (city, state, country, location);
- the place of a phone motion photo's video.

A photo whose metadata cannot be changed safely stays out of the ZIP, such as
a JPEG with a location in a comment or in C2PA's signed block. The dialog and
the ZIP's comment name such photos, and their GEDCOM records stay, so
importing the export lists them as missing. **Keep photo locations** includes
them.

The archive's own originals never change.

## An export is not a backup

Importing an export again gives back the people, families, events, sources
and photos, but not the accounts, members, settings, name forms or the place
structure. Back up the database and the photo directory:
[Backup and restore](../install/backup-and-restore).
