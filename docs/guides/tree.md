# The tree

The **Tree** page shows the family around one person, the focus person, and
arranges it automatically: ancestors above, descendants below, each family's
children together in birth order, and the father's relatives on his side and
the mother's relatives on hers.

<ExampleSwitch />

<Shot name="desktop-tree" roosevelt="The tree of Eleanor Roosevelt's family" kosach="The tree of Lesia Ukrainka's family" />

## Navigation

| Action | How |
| --- | --- |
| Pan | Drag, or swipe on a phone |
| Zoom | Scroll wheel, pinch, or the + and − buttons |
| Show the whole tree | **Fit the whole tree** |
| Return to the focus person | **Centre on the focus** |
| Select a person | Use the focus picker at the top. It selects the person without moving the tree |
| Open a profile in a new tab | Ctrl / Cmd-click or middle-click a card |

The focus person and the zoom level are stored in the URL, so a link opens
the same view.

## The person panel

Click a card to open the person's panel (a bottom sheet on a phone). It shows
their relationship to the focus person, their relatives, where they lived,
research suggestions, and the **Open profile** and **Centre here** buttons.

The panel is read-only. To edit from the tree, turn on
[Research & edit](#research-edit).

## Relationships from the centre

Each card can show the person's **relationship** and **distance** from the
person in the centre: "Your sister · 1/2".

**Centre here** in the panel moves the centre to that person. Relationships,
the relationship line in the panel and the path are then calculated from
that person. A banner above the tree shows "Relations from Tetiana · Back to
you", and the panel shows "Tetiana's brother · 1/2". **Back to you** returns
to your home person. The "You" chip always stays on the home person.

<Shot name="desktop-tree-centre" roosevelt="Relations from Eleanor Roosevelt's mother" kosach="Relations from Lesia Ukrainka's mother" />

## The path between two people

The relationship line in the panel works as a toggle: select it to show the
path from the person in the centre to that person, and select it again to
hide the path. On a computer, **Shift+click** a second card to show the path
between the selected person and that person; the path can also pass through
a couple.

<Shot name="desktop-tree-path" roosevelt="The path from Eleanor Roosevelt to her grandfather" kosach="The path from Lesia Ukrainka to her grandfather" />

## Tree view

**View** (a dialog on a computer, a sheet on a phone) controls which people
are shown and how. Changes take effect immediately and are saved on the
server for your account and this archive.

<Shot name="desktop-tree-view" alt="Tree view" />

| Setting | Options |
| --- | --- |
| **Relatives** | **Direct** ancestors and descendants (the default) · **Siblings**: the direct line plus brothers and sisters · **Blood**: also cousins, nephews and the lines of great-aunts and great-uncles · **All**: also partners' families, in-laws and step relatives |
| **Ancestors, Descendants** | All, or 0 to 8 generations each |
| **Newer generations on top** | Flips the layout vertically: children above, ancestors below |
| **On cards** | Patronymic, Age, City, Relation, Distance |
| **Photo size, Card style** | Small, medium or large; Photo left or Photo on top |
| **Relation names** | English or Українська, on cards, in the panel and on the path. The rest of the app remains in English |
| **Colour by family side** | A coloured stripe on each card: father's side, mother's side, and the partner's side |
| **Minimap** | An overview of the whole tree in a corner when the tree does not fit on the screen. On phones, it is shown while you pan |
| **Generation labels** | Parents, Grandparents, Children… on the left edge, counted from the focus person |

The tree shows at most 600 people. Above that, it shows "Showing 600 of N
relatives"; reduce the number of generations to see everyone. "+N" markers
at the edge of the view show more people.

## Line styles

The **legend** (the ⓘ button in the bottom-left corner) explains each line
style:

| Line | Meaning |
| --- | --- |
| Colour | The family side, when **Colour by family side** is on |
| Double line | A married couple |
| Dashed couple line | Divorced, or the relationship ended |
| Double line down to a child | Adopted or foster child |
| Dotted | Not related by blood |

If a person would appear twice because of a loop in the family, they are
drawn once, and a reference card stands in for the second appearance.

## Research & edit

**Research & edit** in the toolbar switches the tree to an editing mode.
Turning it on does not save or change anything.

<Shot name="desktop-tree-research" alt="Research & edit" />

- Cards without [research suggestions](./research) are dimmed; the other
  cards show the number of suggestions.
- The legend becomes a filter: No parents, One parent missing, No birth date,
  No death date, Unsourced, Conflicts, Duplicates, Photo, Names, Sex unknown.
- The panel offers **Edit** and quick-add buttons: Parent, Partner, Child,
  Sibling.
- "Add parents" placeholders appear above people without parents.

## Export an image

**Export image** saves the whole tree exactly as it is currently displayed:
the same people, card fields and photo size.

<Shot name="desktop-tree-export" alt="Export image" />

| Option | Choices |
| --- | --- |
| **Format** | SVG or PNG |
| **Photos** | On: each card shows its photo, and the file is larger. Off: each card shows a placeholder, and the file is smaller |
| **Colours** | Light (for printing), or As on screen |

Cyrillic fonts are embedded, so the file looks the same on any device.

## On a phone

<div class="phone-shots">

<Shot name="phone-tree" alt="The tree on a phone" />

</div>

View, Export and Research & edit are in the top-right corner, and the panel
opens as a bottom sheet. Everything else works the same way.
