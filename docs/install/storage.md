# Photos and storage

Photos, document scans and portraits are stored as plain files in one
directory on the host; everything else is stored in the database. Back
it up together with the database, the `data-secrets` volume and `.env`
([Backup and restore](./backup-and-restore)).

## File locations

| | |
| --- | --- |
| On the host | `FAMILY_FILES_HOST_DIR`, by default `./family-files` next to the Compose file |
| In the container | `/app/family-files` (`FAMILY_FILES_DIR`) |
| Owner | `10001:10001`. The app sets this owner on the directory at each start, so you do not need to run `chown` |

Files are named by generated IDs, not by the uploaded file name, which is
stored in the database:

| File | Description |
| --- | --- |
| `<archive id>/<media id>.orig` | The original, exactly as uploaded |
| `.thumb`, `.preview` | WebP copies, 480 px and 1600 px, without metadata (orientation applied, GPS dropped) |
| `<portrait id>.portrait` | A person's 256 px square portrait |

Uploads larger than 1 MiB are buffered in `family-files/.multipart-spool`,
and an uploaded GEDCOM file is kept in `family-files/.imports` until the
import finishes or is discarded.

## Supported file types

The file type is detected from the file's content, not from its name.

| Kind | Formats |
| --- | --- |
| Photo | JPEG, PNG, WebP, AVIF. HEIC is not accepted; phones convert photos to JPEG when uploading them |
| Scan | A photo format or PDF |
| Document | A photo format, PDF or plain UTF-8 text |

## Limits

| Setting | Default | Limit and response when exceeded |
| --- | --- | --- |
| `FAMILY_FILE_MAX_BYTES` | 25 MiB (`26214400`) | Size of one file; larger files are rejected with 413 |
| `FAMILY_UPLOAD_FILES_MAX` | 10 | Number of files in one upload |
| `FAMILY_MEDIA_MAX` | 20000 | Number of photos and documents in one archive (uploads: 409). GEDCOM imports fill available slots, including files awaiting a choice, then skip excess files and report them in Import history. |
| `DISK_RESERVE_BYTES` | 512 MiB (`536870912`) | Free disk space to keep: below this, every upload is rejected with 507 and `/api/ready` returns 503 |
| Picture size | 40 MP (PNG, progressive JPEG), 16 MP (WebP, AVIF) | Rejected with 422 |

All sizes are in bytes. Files can still be read when disk space is low;
freeing up space is enough to recover.

::: details Memory use for large images
One image is decoded at a time, at preview size where the format allows it
(baseline JPEG). The pixel limits keep a single decode below about 400 MiB of
the container's 1 GiB. A portrait is rendered from the original the same way.
:::

## File privacy

- Every file request requires API credentials and is limited to the
  caller's archive.
- Files are served with `Cache-Control: private, no-cache` and an `ETag`, so
  the browser revalidates each time and cannot show a cached photo after the
  user signs out.
- Files are served with `X-Content-Type-Options: nosniff` and a sandboxing
  Content Security Policy.
- A photo's GPS position is read once and saved in the archive for the
  [map](../guides/places#the-map). It is removed from photos in an export
  unless you choose to keep it ([Export](../guides/export)).

## File deletion

When you delete a photo, a portrait or a person, the files are removed after
the database change is committed. If the database write for an upload fails,
the files written by that upload are removed.

## Map tiles

The Map page loads tiles in each member's browser directly from a tile
server: OpenStreetMap's standard tiles by default, under the
[OSM tile usage policy](https://operations.osmfoundation.org/policies/tiles/).
Two settings control this; see [Configuration](../reference/configuration#the-map).
