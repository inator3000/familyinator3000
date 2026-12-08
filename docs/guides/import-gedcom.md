# Import a GEDCOM file

Bring a family tree in from another program: a GEDCOM file, or a ZIP with
its photos. Familyinator reads the whole file first and shows what it found;
nothing is written until you say so.

![Import GEDCOM](/screenshots/desktop-import.webp){.shot}

## What it reads

| File | From |
| --- | --- |
| `.ged`, GEDCOM 5.5.1 or 7.0 | Any genealogy program |
| `.zip` or `.gdz` with the photos | Family Tree Builder, Gramps, a GEDZIP |

Character sets: UTF-8, UTF-16, ANSEL, ASCII, Windows-1251 and Windows-1252.
A `CHAR ANSI` file in Cyrillic is detected. If the review's names look wrong,
change the character set there.

## Import a file

1. **People → Import** (under **⋯** on a phone), or **Import it on People**
   on an empty Dashboard. Only owners and editors import.
2. Drop the file, or click to choose it. Familyinator reads it and shows the
   review.
3. Look through **To review** (below), then **Import N people**.
4. The import runs on the server, with its progress. You can close the window
   and come back, or **Cancel**: cancelling removes what it wrote.

Everything comes in as new records, beside what the archive already has.

## The review

The review says which program wrote the file, its version, size, character
set and counts, and lists what deserves a look:

| Section | What it means |
| --- | --- |
| **Missing media** | The file links photos by a path that is not in the upload. They import as placeholders; upload the files later |
| **Possible duplicates** | Someone already in the archive, or in the file twice, by the [duplicates rule](./research#possible-duplicates). They import as separate people; merge them later |
| **Conflicting dates** | Two records disagree. Both are kept, the first is preferred |
| **Families that disagree** | Two records of one couple say different things about a child (birth, adopted, foster). Choose the answer; the first family's is chosen |
| **Places** | Places to match or create |
| **Possibly living** | Counted from their own dates only. Once imported, the archive decides from the whole family |
| **Kept lines** | Lines the archive has no field for. They are kept with their record, exactly as written, and the export writes them back |
| **Broken pointers** | Pointers to records that are not in the file. They are left out |
| **Dates read from a local form** | `07.07.2012`, `7 липня 2012 р.`: each is read as that date, and keeps its text as the date's phrase |

## What comes in

Names with their parts and types, events, families with child order and
relations, places with coordinates, sources, repositories and citations,
photos with the regions of the people on them and portraits, and notes.
Two family records of one couple become one family.

## Missing photos

The archive lists the media files the import still waits for, under
**Missing media files**. Drop the photos or a ZIP there to attach them, or
delete the placeholders. Until then the people, events and sources show a
placeholder.

## While an import runs

The archive is read-only until the import ends. Every page says "Import in
progress — editing resumes when it finishes", with its progress, and edits
are off. Reading, your own settings and the import's own controls stay open.
One import runs per archive at a time.

## Undo an import

The import history lists each file, when and by whom. **Undo this import**
deletes what it made, as long as none of it has been changed, added to,
merged, used by a later import or made a Home person. After that, the
history says what changed: remove or merge those records by hand.

## Limits

| Limit | Default |
| --- | --- |
| The upload | 1 GiB |
| The GEDCOM text in it | 64 MiB |
| ZIP entries | 20 000 |
| Lines | 2 000 000 |
| Records | 200 000 |
| Each photo | 25 MiB |

The server sets them ([Configuration](../reference/configuration#gedcom-import)).
A 5 000-person file (2.2 MB) imports in about 10 seconds.

## Coming back from Familyinator

A file Familyinator exported comes back with what GEDCOM can hold. Our own
[extension tags](../reference/gedcom-extensions), such as patronymics and
"Goes by", are read back too.
