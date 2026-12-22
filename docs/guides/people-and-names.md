# People and names

Each person has a page with their names, family, events, photos and sources.
A person can have any number of names, in any script.

<ExampleSwitch />

<Shot name="desktop-person" roosevelt="Eleanor Roosevelt's page" kosach="Lesia Ukrainka's page" />

## Add a person

- **The first person:** on an empty Dashboard, select **Add person**. Tick
  **This is me** if the person is you; you then become the archive's home
  person.
- **A relative:** on a person's page, use the **+** button on the Relatives
  card, or use the tree in [Research & edit](./tree#research-edit) mode. The
  same form adds a new person or links an existing one, together with the
  relationship.
- **Anyone else:** select **Add person** on the People page.

When you add a child, the form asks for the other parent: a partner,
"Without a partner" or "Someone else…".

## Names

A person can have any number of names. The first name is the display name
and is used throughout the app; the others are included in search and shown
on the person's page.

<Shot name="desktop-person-edit" roosevelt="Edit person: Eleanor Roosevelt's names" kosach="Edit person: Lesia Ukrainka's names" />

| Name type | Use |
| --- | --- |
| **Birth** | The name the person was born with |
| **Married** | A name taken at marriage. A second name is set to Married by default |
| **Also known as** | Pen names, stage names, a name in another language |
| **Religious** | A name taken in religious life |
| **Other** | Any other name |

Each name has these parts:

| Part | Example | Notes |
| --- | --- | --- |
| Given names | Anna Eleanor | First and middle names |
| Goes by | Eleanor | The name the person is usually called by (see below) |
| Patronymic | Петрівна | The name derived from the father's name. Only shown while patronymics are enabled |
| Surname | Roosevelt | |
| Prefix, Suffix | Rev., Jr. | Under **More** |
| Nickname | Hanusia | Under **More**. The page heading shows it in quotes: John Fitzgerald "Jack" Kennedy Jr. |
| Note | | Under **More** |

Each name can have its own source citations, in the same way as an event.

The display name ends with the suffix: "John Fitzgerald Kennedy Jr.". On the
People page, a married woman's maiden name is shown as "née X" under her
name.

### Goes by

If a person has two or more given names, the form shows a chip for each name
under Given names. Tap a chip to set the name the person goes by; tap it
again to clear it.

This name is used in short forms: tree cards, relationship labels
("Woodrow's wife"), Upcoming and notifications. The full name, search,
sorting and GEDCOM export always include all given names.

### Patronymics

Each archive has a setting for this: **Settings → Archive → Names →
Patronymics**, enabled by default.

| Patronymics | Effect |
| --- | --- |
| **On** | The Add and Edit forms include a Patronymic field, and tree cards can show it |
| **Off** | The Add and Edit forms hide the Patronymic field (existing patronymics are kept), the Suffix field is placed next to the surname, and tree cards do not show patronymics |

Changing the setting never changes the stored names.

### Suggestions from name forms

When you add a child, Familyinator suggests a patronymic and surname based
on the father's name ("Петро" → "Петрович" / "Петрівна", "Косач" → "Косач").
When you add a father, it suggests his given name based on the child's
patronymic. Suggestions appear as chips under the field: tap one to fill in
the field. Fields are never filled in automatically.

If the person's sex is not set yet, choosing a patronymic that implies a sex
also sets it, and the form shows a note: "Female · from the patronymic
Петрівна."

The suggestions come from the archive's **name forms** in **Settings →
Archive → Name forms**. Each archive starts with a Ukrainian set of rules,
which members can edit:

<Shot name="desktop-name-forms" alt="Name forms" only="kosach" note="Shown from the Kosach family whichever example family is chosen: the Roosevelt archive has patronymics turned off." />

| Rule type | Example |
| --- | --- |
| A patronymic from a specific father's name | Микола → Миколайович / Миколаївна |
| A patronymic from a name ending | -ій → -ійович / -іївна |
| The feminine form of a surname | -ський → -ська |

Use **Try a name** to test how the rules handle a name before you rely on
them. A surname that matches no rule is the same for both sexes.

## Finding people

- **Search**: press `/` or `Ctrl K` on any page (or tap the magnifying glass
  on a phone). Search finds people, places and sources by any of their
  names, as well as pages of the app.
- The **People** page lists everyone, with filters and sorting.

Search works across scripts: "Kosach" finds "Косач" using the Ukrainian
transliteration standard (KMU 2010).

<Shot name="desktop-people" alt="People" />

| People filter | Shows |
| --- | --- |
| Living, Sex | People matching the selected value |
| Conflicts | People with conflicting claims ([Sources](./sources#proof-marks)) |
| Missing parents | People with a missing parent in their birth family |
| Unsourced | People with at least one fact that has no source |
| Research to-do | The people behind a row of the Dashboard's [Research to-do](./research): possible duplicates, no birth date, and so on |
| Close family | Your own [close family](./close-family) list |

Once a home person is set, the default sort order is **Closest to you**: the
home person, their partners and blood relatives by closeness, then relatives
by marriage, then everyone else. You can also sort by name, birth date or
most recently edited.

## Living or deceased

Familyinator determines this automatically, and the person's page shows the
reason:

- a death, burial or cremation event means the person is deceased;
- otherwise, the birth date is used: a person born more than 110 years ago
  is deceased;
- if there is no birth date, relatives' dates are used: a descendant `g`
  generations down who was born more than `110 − 15·g` years ago (95 for a
  child, 80 for a grandchild, up to seven generations), or a partner or
  sibling born more than 110 years ago.

Everyone else is treated as living.

To override this, change **Living** from Auto to Living or Deceased.

## Merge duplicates

To combine two records of the same person into one, open the page of the
record you want to remove and select **⋯ → Merge into another person…**.

1. Select the person to keep.
2. Before anything changes, a comparison shows both records side by side and
   what will be moved. Different dates and places are kept side by side as
   competing records. If the two disagree on how a child belongs to a parent,
   you choose the answer. Where only one answer can stay (the sex, the Living
   setting, **Goes by** of the same name, the portrait), the person you keep
   has theirs, and the comparison lists what is dropped. A couple is Married if
   either record says so.
3. Select Merge. The person you keep retains their ID, name and portrait, and
   receives the other record's names, events, families, citations and
   photos. The biographies are joined. Identical events are kept only once. Old links to the merged
   person open the remaining person.

::: warning
A merge cannot be undone. You cannot merge a person with themselves, with
their own ancestor, descendant or partner, or when the remaining person
would end up with a third birth parent.
:::

Research suggestions list [possible duplicates](./research#possible-duplicates).

## Delete a person

**⋯ → Delete person** lists everything that will be deleted along with the
person before anything is deleted.
