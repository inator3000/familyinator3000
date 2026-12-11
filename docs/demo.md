# Try the demo

**[demo.family.inator3000.app](https://demo.family.inator3000.app)** is a
shared instance that anyone can use. The sign-in form is prefilled with the
shared account, `demo` with the password `familyinator3000`, so you only need
to select **Sign in**.

<Shot name="desktop-signin-demo" alt="The demo's sign-in page" common />

::: warning Shared and reset every hour
Everyone uses the same account, and the data is reset every hour, on the
hour (UTC). The line above the account menu shows the time of the next
reset. Do not enter any private information.
:::

## Demo data

Two archives of historical people, built from
[Wikidata](https://www.wikidata.org) (CC0). The demo opens on the Roosevelt
family; switch to the other archive with the account menu at the bottom of
the sidebar.

| Archive | Contents |
| --- | --- |
| **Roosevelt family** | The Roosevelts, 34 people. English names with patronymics turned off, "Goes by" names (Eleanor, Franklin), the suffixes Sr., Jr. and III, and nicknames. Home person: Eleanor Roosevelt. |
| **Косачі й Драгоманови** | Lesia Ukrainka's family: the Kosaches and the Drahomanovs, 38 people. Ukrainian names with patronymics, birth and married names, pen names, Julian dates, and Zviahel, which was Novohrad-Volynskyi from 1795 to 2022. Home person: Lesia Ukrainka. |

Every fact cites the person's Wikidata item as its source. Most people have a
portrait from Wikimedia Commons; the demo only uses public domain and CC0
files, and each photo's description gives its author, licence and source
page.

## Things to try

- Open **Tree**, select a person and select their relationship line to see
  the path to them. → [The tree](./guides/tree)
- In **Косачі й Драгоманови**, open Lesia Ukrainka's page and look at her names: birth name, pen name,
  married name. → [People and names](./guides/people-and-names)
- Open **Places** → Zviahel to see its names over time, then **Map**.
  → [Places](./guides/places)
- Turn on **Research & edit** on the tree. → [Research suggestions](./guides/research)
- Export the archive as GEDCOM from **Settings → Archive**. → [Export](./guides/export)

## Disabled features

You can add, edit and delete people, families, events, places and sources;
the next reset restores the original data. The following features are
disabled, and the app shows this before you try to use them:

- uploads: photos, scans, files for missing media, GEDCOM imports and
  pictures;
- changes to the shared account and its sign-ins;
- invites, members and API tokens;
- deleting a workspace, and instance administration;
- Web Push and ntfy. Close family dates still appear under the bell.

To run your own demo, see [Running a public demo](./administration/public-demo).
