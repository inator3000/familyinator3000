---
layout: home

hero:
  name: Familyinator 3000
  text: Self-hosted family history
  tagline: Record people, their names in any script and how they are related, with events, places, sources and photos. The family tree is laid out automatically.
  image:
    src: /logo.svg
    alt: Familyinator 3000
  actions:
    - theme: brand
      text: Get started
      link: /install/requirements
    - theme: alt
      text: Try the demo
      link: /demo
    - theme: alt
      text: Overview
      link: /overview

features:
  - icon: 🌳
    title: Automatic tree layout
    details: Ancestors and descendants are arranged around the focus person and coloured by family side. You can see what any two people are to each other and how they are connected, and export the tree as SVG or PNG.
    link: /guides/tree
  - icon: ✍️
    title: Names in any script
    details: Record birth and married names, patronymics, a "Goes by" name and nicknames in any script, and search for them in any other script. Name forms are used to suggest a child's patronymic and surname.
    link: /guides/people-and-names
  - icon: 📅
    title: Dates as they appear in records
    details: Exact, approximate, before, after and between dates, in the Julian or Gregorian calendar, as in GEDCOM. A timeline of lives and events, and a list of upcoming birthdays and anniversaries.
    link: /guides/events-and-dates
  - icon: 🗺️
    title: Historical place names
    details: Record every name a town has had and every region it has belonged to, with dates. Events show the place name at the time of the event and the current name. All places can be shown on a map.
    link: /guides/places
  - icon: 📜
    title: Sources and evidence
    details: Cite a source for any name or event, with the page, quality and transcribed text. Each fact is marked as confirmed, unsourced or in conflict, and research suggestions show which records to look for next.
    link: /guides/sources
  - icon: 🔁
    title: GEDCOM import and export
    details: Import a GEDCOM 5.5.1 or 7.0 file from Family Tree Builder, Gramps or another program, with its photos, after reviewing it. Export the whole archive as GEDCOM, and undo an import if needed.
    link: /guides/import-gedcom
---

<div class="home-shots">

<ExampleSwitch />

<Shot name="desktop-tree" roosevelt="The tree of Eleanor Roosevelt's family" kosach="The tree of Lesia Ukrainka's family" />

</div>

<div class="home-phones">

<Shot name="phone-dashboard" alt="The dashboard on a phone" />
<Shot name="phone-person" roosevelt="Eleanor Roosevelt's page on a phone" kosach="Lesia Ukrainka's page on a phone" />
<Shot name="phone-tree" alt="The tree on a phone" />

</div>

<div class="home-more">

## Try it first

The [demo](/demo) contains two real families from Wikidata, the Roosevelts
and Lesia Ukrainka's, with portraits. Sign in as `demo`, password
`familyinator3000`; the data is reset every hour.

[Open the demo →](https://demo.family.inator3000.app)

## Self-hosted

Familyinator runs as one container with your own PostgreSQL database. You can
share an archive by invite with owner, editor and viewer roles, sign in with
OpenID Connect, install the web app on a phone with push notifications, and
use the HTTP API with tokens.

[Install with the setup script →](/install/quick-start)

</div>
