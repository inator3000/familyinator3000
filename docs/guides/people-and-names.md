# People and names

Every person has a page with their names, family, events, photos and
sources. People can have as many names as they had in life, in any script.

![Lesia Ukrainka's page](/screenshots/desktop-person.webp){.shot}

## Add a person

- **The first person:** on an empty Dashboard, **Add person**. Tick **This
  is me** for yourself: you become the archive's Home person.
- **A relative:** on a person's page, the **+** of the Relatives card, or on
  the tree in [Research & edit](./tree#research-edit) mode. One form adds a
  new person or links an existing one, with the relation.
- **Anyone:** **Add person** on People.

A new child asks for the other parent: a partner, "Without a partner" or
"Someone else…".

## Names

A person has any number of names. The first is the display name, shown
everywhere; the others are found by search and shown on the person's page.

![Edit person: names](/screenshots/desktop-person-edit.webp){.shot}

| Name type | For |
| --- | --- |
| **Birth** | The name they were born with |
| **Married** | A name taken at marriage. A second name starts as Married |
| **Also known as** | Pen names, stage names, a name in another language |
| **Religious** | A name taken in religious life |
| **Other** | Anything else |

Each name has these parts:

| Part | Example | Notes |
| --- | --- | --- |
| Given names | Anna Eleanor | First and middle names |
| Goes by | Eleanor | The name they are called by (below) |
| Patronymic | Петрівна | The name from the father. Only while patronymics are on |
| Surname | Roosevelt | |
| Prefix, Suffix | Rev., Jr. | Under **More** |
| Nickname | Hanusia | Under **More**. The page's heading puts it in quotes: John Fitzgerald "Jack" Kennedy Jr. |
| Note | | Under **More** |

Each name can cite its own sources, like an event.

The display name ends with the suffix: "John Fitzgerald Kennedy Jr.". A
married woman's row on People shows "née X" under her name.

### Goes by

With two or more given names, the form offers a chip per word under Given
names. A tap sets the name the person goes by; a second tap clears it.

Short forms use it: tree cards, relation labels ("Woodrow's wife"), Upcoming
and notifications. The full name, search, sorting and GEDCOM keep every given
name.

### Patronymics

Each archive has a switch: **Settings → Archive → Names → Patronymics**, on
by default.

| Patronymics | What changes |
| --- | --- |
| **On** | Add and Edit ask for a patronymic, and tree cards can show it |
| **Off** | Add and Edit leave the Patronymic out (a name that has one keeps it), Suffix sits by the surname, tree cards show no patronymic |

Names themselves never change with the switch.

### Suggestions from name forms

When you add a child, Familyinator suggests the patronymic and surname from
the father ("Петро" → "Петрович" / "Петрівна", "Косач" → "Косач"). Adding a
father, it suggests his given name from the child's patronymic. Suggestions
are chips under the field: a tap fills it, and nothing is filled silently.

A patronymic chip for one sex also sets a still-unknown sex, and says so:
"Female · from the patronymic Петрівна."

The rules are the archive's **name forms**, in **Settings → Archive → Name
forms**. Every archive starts with a Ukrainian set, which members edit:

![Name forms](/screenshots/desktop-name-forms.webp){.shot}

| Rule kind | Example |
| --- | --- |
| A patronymic from an exact father's name | Микола → Миколайович / Миколаївна |
| A patronymic from an ending | -ій → -ійович / -іївна |
| A surname's feminine form | -ський → -ська |

**Try a name** shows what the rules make of a name before you rely on them.
A surname no rule fits stays the same for both sexes.

## Finding people

- **Search**: press `/` or `Ctrl K` on any page (the magnifier on a phone).
  It finds people, places and sources by any of their names, and the app's
  pages.
- **People** lists everyone, with filters and a sort.

Search works across scripts: "Kosach" finds "Косач", through the Ukrainian
transliteration (KMU 2010).

![People](/screenshots/desktop-people.webp){.shot}

| People filter | Shows |
| --- | --- |
| Living, Sex | As it says |
| Conflicts | People with conflicting claims ([Sources](./sources#proof-marks)) |
| Missing parents | People whose birth family lacks a parent |
| Unsourced | People with a fact that cites no source |
| Close family | Your own [close family](./close-family) |

The default sort, once a Home person is set, is **Closest to you**: the Home
person, partners and blood relatives by closeness, then relatives by
marriage, then everyone else. You can also sort by name, birth or recent
edits.

## Living or deceased

Familyinator works it out, and the person's page says why:

- a death, burial or cremation means deceased;
- otherwise the birth date decides: born more than 110 years ago is
  deceased;
- without a birth date, relatives decide: a descendant `g` generations down
  born more than `110 − 15·g` years ago (a child 95, a grandchild 80, up to
  seven generations), or a partner or sibling born more than 110 years ago.

Anyone else counts as living.

To override it, set **Living** to Living or Deceased instead of Auto.

## Merge duplicates

Two records of one person become one: **⋯ → Merge into another person…** on
the page of the one that should go.

1. Pick the person who stays.
2. The comparison shows both side by side, and what moves, before anything
   changes. It asks about every conflict.
3. Merge. The one who stays keeps their id, name and portrait, and gains the
   other's names, events, families, citations and photos. Identical events
   are kept once. An old link to the merged person opens the survivor.

::: warning
A merge cannot be undone. It is refused for a person with themselves, with
their own ancestor, descendant or partner, and when the survivor would get a
third birth parent.
:::

Research suggestions point at [possible duplicates](./research#possible-duplicates).

## Delete a person

**⋯ → Delete person** names what goes with them before anything is
deleted.
