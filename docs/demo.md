# Try the demo

**[demo.family.inator3000.app](https://demo.family.inator3000.app)** is a
shared instance anyone can use. Its sign-in page comes filled in with the
shared account, `demo` with the password `familyinator3000`: just press
**Sign in**.

![The demo's sign-in page](/screenshots/desktop-signin-demo.webp){.shot}

::: warning Shared and reset every hour
Everyone uses the same account, and the data is put back every hour, on the
hour (UTC). The line above the account says when the next reset is. Don't
enter anything private.
:::

## What is in it

Two archives of people who died long ago, built from
[Wikidata](https://www.wikidata.org) (CC0). Switch between them with the
account block at the foot of the sidebar.

| Archive | What it shows |
| --- | --- |
| **Косачі й Драгоманови** | Lesia Ukrainka's family: the Kosaches and the Drahomanovs, 38 people. Ukrainian names with patronymics, birth and married names, pen names, Julian dates, and Zviahel, which was Novohrad-Volynskyi from 1795 to 2022. Home person: Lesia Ukrainka. |
| **Roosevelt family** | The Roosevelts, 34 people. English names with patronymics off, "Goes by" Eleanor and Franklin, Sr., Jr. and III, nicknames. Home person: Eleanor Roosevelt. |

Every fact cites the person's Wikidata item as its source. Most people have a
portrait from Wikimedia Commons; the demo uses public-domain and CC0 files
only, and each photo's description names its author, licence and source page.

## Things to try

- Open **Tree**, pick someone and press their relation line to see the path
  to them. → [The tree](./guides/tree)
- Open Lesia Ukrainka's page and look at her names: birth name, pen name,
  married name. → [People and names](./guides/people-and-names)
- Open **Places** → Zviahel to see its names over time, then **Map**.
  → [Places](./guides/places)
- Turn on **Research & edit** on the tree. → [Research suggestions](./guides/research)
- Export the archive as GEDCOM from **Settings → Archive**. → [Export](./guides/export)

## What is off in the demo

You may add, edit and delete people, families, events, places and sources;
the next reset puts everything back. These are off, and the app says so
before you try:

- uploads: photos, scans, files for missing media, GEDCOM imports and
  pictures;
- changes to the shared account and its sign-ins;
- invites, members and API tokens;
- deleting a workspace and the instance's administration;
- Web Push and ntfy. Close family dates still reach the bell.

To run a demo of your own, see [Running a public demo](./administration/public-demo).
