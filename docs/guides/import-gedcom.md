# Import a GEDCOM file

You can import a family tree from another program as a GEDCOM file, or as a
ZIP file that also contains its photos. Familyinator reads the whole file
first and shows a summary for review; nothing is saved until you confirm the
import.

<ExampleSwitch />

<Shot name="desktop-import" alt="Import GEDCOM" />

## Supported files

| File | Source |
| --- | --- |
| `.ged`, GEDCOM 5.5.1 or 7.0 | Any genealogy program |
| `.zip` or `.gdz` with the photos | Family Tree Builder, Gramps, a GEDZIP |

Supported character sets: UTF-8, UTF-16, ANSEL, ASCII, Windows-1251 and
Windows-1252. Cyrillic in a `CHAR ANSI` file is detected automatically. If
names in the review look wrong, change the character set there.

## Import a file

1. Select **People → Import** (under **⋯** on a phone), or **Import it on
   People** on an empty Dashboard. Only owners and editors can import.
2. Drag and drop the file, or click to choose it. Familyinator reads it and
   shows the review.
3. Check the **To review** list (see below), then select **Import N
   people**.
4. The import runs on the server and shows its progress. You can close the
   window and come back later, or select **Cancel**; cancelling removes
   everything the import has written.

All data is imported as new records, alongside the existing data in the
archive.

## The review

The review shows which program created the file, its version, size,
character set and record counts, and lists the items you should check:

| Section | Meaning |
| --- | --- |
| **Missing media** | The file refers to photos at paths that are not included in the upload. They are imported as placeholders; you can upload the files later |
| **Possible duplicates** | A person who is already in the archive, or who appears twice in the file, according to the [duplicates rule](./research#possible-duplicates). They are imported as separate people; you can merge them later |
| **Conflicting dates** | Two records disagree. Both are kept, and the first one is marked as preferred |
| **Families that disagree** | Two records for the same couple give different relationships for a child (birth, adopted, foster). Choose the correct one; by default, the first family's value is used |
| **Places** | Places to match with existing places or to create |
| **Possibly living** | Determined from the person's own dates only. After the import, the archive uses the whole family to decide |
| **Kept lines** | Lines for which the archive has no field. They are stored with their record exactly as written, and are included again in exports. Lines under a note, such as its source, stay with the note |
| **Broken pointers** | References to records that are not in the file. They are skipped |
| **Dates read from a local form** | `07.07.2012`, `7 липня 2012 р.`: each is interpreted as that date, and the original text is kept as the date phrase |

## What is imported

Names with their parts and types, events, families with the order of
children and their relationships, places with coordinates, sources,
repositories and citations, photos with marked areas for the people in them
and portraits, and notes. Two family records for the same couple are
combined into one family.

## Missing photos

The archive lists the media files that the import is still waiting for
under **Missing media files**. Until they are added, the people, events and
sources show a placeholder image. To add them:

- Drag and drop the photos there. Each photo is matched by its file name.
- Drag and drop a ZIP file of the program's photo folder. Each file is
  matched by its path, so photos with the same name in different folders stay
  apart. A file name without a matching folder counts only if a single
  missing file has that name.
- Select the upload button next to a file in the list and choose its photo. The
  photo can have any name.

A photo added later gets the same marked areas, portrait, date and place as
one imported with the file. You can also delete the placeholders.

### Choose whose photo it is

If a file name matches several missing files with different paths, for
example `One/portrait.jpg` and `Two/portrait.jpg`, nothing is attached. Select
**Choose** to see the photo with each path, and the people and events that
the path belongs to. Select one or more of them, or **None of these** to keep
the photo in **Photos** without a link. This also applies to photos in the ZIP
file of an import. Until you choose, the photo is in **Photos**, linked to
nobody.

If you drop the same loose photo again after choosing `One/portrait.jpg`,
you'll still be asked before it goes to `Two/portrait.jpg`, even if that's
the only path left. A different photo with that name can still match the
remaining path automatically.

## During an import

The archive is read-only until the import is complete. Every page shows
"Import in progress — editing resumes when it finishes" with the progress,
and editing is disabled. You can still view data, change your own settings
and use the import controls. Only one import can run in an archive at a
time.

Photos awaiting a choice count towards the archive's media limit too. If
the archive fills up, the import continues without the excess files.
**Import history** shows how many were skipped and up to five file names.
The missing files list marks matching paths that reached the limit.

## Undo an import

The import history lists each file, with the time and the user who imported
it. **Undo this import** deletes the records the import created, provided
that none of them has been changed, added to, merged, used by a later import
or set as the home person. Otherwise, the history shows what has changed,
and you need to remove or merge those records manually.

## Limits

| Limit | Default |
| --- | --- |
| Upload size | 1 GiB |
| GEDCOM text in the upload | 64 MiB |
| ZIP entries | 20 000 |
| Lines | 1 000 000 |
| Records | 200 000 |
| Each photo | 25 MiB |

The limits are set on the server ([Configuration](../reference/configuration#gedcom-import)).
A file with 5 000 people (2.2 MB) takes about 10 seconds to import.

## Re-importing a Familyinator export

When you import a file exported from Familyinator, everything that GEDCOM
can represent is restored. Familyinator's own
[extension tags](../reference/gedcom-extensions), such as patronymics and
"Goes by", are also imported.
