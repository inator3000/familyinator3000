# Families and relations

A family is a couple and their children. All relationships in the archive,
from a parent to a fourth cousin's in-law, are calculated from families.

<ExampleSwitch />

<Shot name="desktop-person-relatives" roosevelt="The Relatives card on Eleanor Roosevelt's page" kosach="The Relatives card on Lesia Ukrainka's page" />

## Family records

| Part | Contents |
| --- | --- |
| **Partners** | Up to two people. A family can also have a single parent, or children with no partner recorded |
| **Kind** | Married, Partners or Unknown |
| **Children** | In birth order. Each child is a **Birth**, **Adopted** or **Foster** child of each partner, or **Unknown** |
| **Events** | Marriage, engagement, divorce, separation, annulment, or a custom family event |
| **Evidence** | Sources for the family and for each child's relationship to it |

A family of kind Unknown that has a Marriage event is treated as married
everywhere in the app. Edit family shows a note about this and offers **Set
to Married**.

## The Relatives card

A person's page shows their family in sections:

| Section | Contents |
| --- | --- |
| **Parents** | Father and mother, with "Add father / Add mother" if one is missing. Step-parents are also listed. The heading is "Adoptive" or "Foster parents" when all parents in the section are adoptive or foster parents |
| **One section for each family the person has formed** | The heading is the partner's role, "Husband", "Wife", "Spouse" or "Partner" ("Children" if there is no partner). The section lists the partner, the marriage and the children |
| **Brothers and sisters** | Always the last section |

Each section heading has a pencil icon that opens Edit family. "Married 1962"
and "Divorced …" link to the event; "No marriage recorded" has a **+** button
to add one. Viewers do not see any editing controls.

## Add relatives

- **From a person's page:** select **+** on the Relatives card and choose the
  relationship. You can add a new person or link someone already in the
  archive, and choose the family if there is more than one.
- **From the tree:** in [Research & edit](./tree#research-edit) mode, use the
  panel's quick-add buttons (Parent, Partner, Child, Sibling) or the
  "Add parents" placeholders on the cards.
- **From Edit family:** select **Add a new child** or **Link a child**.

## Step relatives

Step-parents are not stored; they are derived from the parents'
partnerships. A child belongs to their birth parents' family, and a
stepmother is related to the child through her marriage to the father. The
same applies to step-siblings and in-laws.

## Validation rules

The family structure must follow a few rules. If a change would break one,
it is not saved, and the app shows the reason:

- Nobody can be their own ancestor.
- A child has at most two birth parents.
- A couple can have only one family.

Adding a partner who is one of the person's own ancestors is allowed, but
the app shows a warning that uses the same relationship names as the tree.

## Relationship names and coefficient

Familyinator shows how each person is related to the home person, or to the
focus person on the tree: "great-great-uncle", "first cousin once removed",
"stepfather", "sister-in-law". Next to the relationship name is the
coefficient of relationship as a fraction: 1/2 for a parent, 1/8 for a first
cousin, none for an in-law.

The tree can show [the path](./tree#the-path-between-two-people) for any
relationship. On the tree, relationship names are available in English or
Ukrainian ([Tree view](./tree#tree-view)).
