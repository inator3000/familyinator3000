# Changelog

## Unreleased

- First scaffold: sign-in, invites, users, workspaces, API tokens and settings.
- People, families and events API: people with any number of names in any script (birth, married, also known as, religious, other; search across scripts through a KMU 2010 transliteration key), families as unions of up to two partners with children and their birth / adopted / step / foster relation to each partner (a graph: nobody their own ancestor, at most two birth parents, one family per pair), individual and family events with participants in roles and a preferred claim per type, genealogical dates (GEDCOM 5.5.1 / 7.0 grammar, Julian calendar, bounds, sort keys). Derived per person: display name, birth surname, lifespan, living, conflicts, age. Person pages with parents, partners, children and full / half / step / adoptive siblings, one-call quick add of a parent, partner, child or sibling, the tree window around a focus (`/api/tree`), the home person and the dashboard. Migration `0002_people` adds the tables.
