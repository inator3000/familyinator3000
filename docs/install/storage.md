# Photos and storage

Photos, document scans and portraits are plain files in one directory on the
host; everything else is in the database. The two belong together: back them
up as a pair ([Backup and restore](./backup-and-restore)).

## Where the files are

| | |
| --- | --- |
| On the host | `FAMILY_FILES_HOST_DIR`, by default `./family-files` next to the Compose file |
| In the container | `/app/family-files` (`FAMILY_FILES_DIR`) |
| Owner | `10001:10001`. The app hands the directory to that user at each start; no `chown` by hand |

Files are named by generated ids, never by the uploaded name, which stays in
the database:

| File | What it is |
| --- | --- |
| `<archive id>/<media id>.orig` | The original, exactly as uploaded |
| `.thumb`, `.preview` | WebP copies, 480 px and 1600 px, without metadata (orientation applied, GPS dropped) |
| `<portrait id>.portrait` | A person's 256 px square portrait |

Uploads larger than 1 MiB spool to `family-files/.multipart-spool`, and a
GEDCOM upload waits in `family-files/.imports` until its import ends or is
discarded.

## What is accepted

Types are judged by the file's bytes, never by its name.

| Kind | Formats |
| --- | --- |
| Photo | JPEG, PNG, WebP, AVIF. HEIC is refused; phones convert to JPEG when they upload |
| Scan | A photo format or PDF |
| Document | A photo format, PDF or plain UTF-8 text |

## Limits

| Setting | Default | What happens past it |
| --- | --- | --- |
| `FAMILY_FILE_MAX_BYTES` | 25 MiB (`26214400`) | One file; larger answers 413 |
| `FAMILY_UPLOAD_FILES_MAX` | 10 | Files in one upload |
| `FAMILY_MEDIA_MAX` | 20000 | Photos and documents in one archive (409) |
| `DISK_RESERVE_BYTES` | 512 MiB (`536870912`) | Free space kept on the disk: below it every upload answers 507 and `/api/ready` answers 503 |
| Picture size | 40 MP (PNG, progressive JPEG), 16 MP (WebP, AVIF) | Refused with 422 |

All sizes are plain bytes. Reads keep working when the disk is short;
freeing space is enough to recover.

::: details How big pictures stay within memory
One image is decoded at a time, and at preview scale where the format allows
it (baseline JPEG). The pixel limits keep one decode under about 400 MiB of
the container's 1 GiB. A portrait is rendered from the original the same way.
:::

## Privacy of the files

- Every read needs the API's credentials and stays inside the caller's
  archive.
- Reads are `Cache-Control: private, no-cache` with an `ETag`, so a browser
  revalidates each time and a signed-out browser cannot show a cached photo.
- Files are served with `X-Content-Type-Options: nosniff` and a sandboxing
  Content Security Policy.
- A photo's GPS position is read once into the archive for the
  [map](../guides/places#the-map), and is taken out of photos in an export
  unless you ask to keep it ([Export](../guides/export)).

## When files go away

Deleting a photo, a portrait or a person removes the files once the database
change has committed. An upload whose database write fails removes the files
it wrote.

## The map's tiles

The Map page loads its tiles in each member's browser, straight from a tile
server: OpenStreetMap's standard tiles by default, under the
[OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/).
Two settings change that; see [Configuration](../reference/configuration#the-map).
