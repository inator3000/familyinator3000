---
layout: home

hero:
  name: Familyinator 3000
  text: Your family's history, on your own server
  tagline: People with their names in any script, how they are related, and the events, places, sources and photos that tell their story. A tree that draws itself.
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
      text: What it is
      link: /overview

features:
  - icon: 🌳
    title: A tree that draws itself
    details: Ancestors and descendants laid out around whoever is in the centre, coloured by family side. Relation names and the path between any two people, and an SVG or PNG export.
    link: /guides/tree
  - icon: ✍️
    title: Names as families write them
    details: Birth and married names, patronymics, "Goes by", nicknames, names in any script, found across scripts. Name forms suggest a child's patronymic and surname.
    link: /guides/people-and-names
  - icon: 📅
    title: Dates as records say them
    details: Exact, about, before, after, between, Julian or Gregorian, the way GEDCOM writes them. A timeline of lives and events, and birthdays and anniversaries ahead.
    link: /guides/events-and-dates
  - icon: 🗺️
    title: Places that change names
    details: A town keeps every name it had and every region it lay in, with dates. Each event names its place as it was then, and as it is today. A map of them all.
    link: /guides/places
  - icon: 📜
    title: Sources and evidence
    details: Every name and event can cite its record, with page, quality and text. Facts show as confirmed, unsourced or in conflict, and suggestions say what to look for next.
    link: /guides/sources
  - icon: 🔁
    title: GEDCOM in and out
    details: Import from Family Tree Builder, Gramps or any GEDCOM 5.5.1 or 7.0 file, with its photos, after a review. Export the whole archive back, and undo an import.
    link: /guides/import-gedcom
---

<div class="home-shots">

![The tree of Lesia Ukrainka's family](/screenshots/desktop-tree.webp){.shot}

</div>

<div class="home-phones">

![The dashboard on a phone](/screenshots/phone-dashboard.webp)
![A person's page on a phone](/screenshots/phone-person.webp)
![The tree on a phone](/screenshots/phone-tree.webp)

</div>

<div class="home-more">

## Try it first

The [demo](/demo) holds two real families from Wikidata, Lesia Ukrainka's
and the Roosevelts, with portraits. Sign in as `demo`, password
`familyinator3000`; the data is reset every hour.

[Open the demo →](https://demo.family.inator3000.app)

## Runs on your own server

One container next to your own PostgreSQL. Archives shared by invite with
owner, editor and viewer roles, single sign-on with OpenID Connect, an
installable web app with push notifications, and an HTTP API with tokens.

[Install with Docker Compose →](/install/docker-compose)

</div>
