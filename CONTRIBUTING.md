# Contributing

Bug reports, questions and pull requests are welcome on
[GitHub](https://github.com/inator3000/familyinator3000/issues). Report a
security problem privately instead: see [SECURITY.md](SECURITY.md).

## Reporting a bug

Say which version you run (Settings, or `/api/version`), what you did, what you
expected and what happened. For a server problem, add the lines from
`docker compose logs app`. Remove names, addresses and anything else about your
family first: a GEDCOM file or a screenshot often shows living people.

## Changing the code

[Development](docs/reference/development.md) describes the project structure,
the checks and the docs site. All the commands there run from a clone of this
repository. You need Python with [uv](https://docs.astral.sh/uv/) and Node; the
tests use SQLite unless you give them a PostgreSQL server.

- Open an issue before a large change, so that you do not build something that
  does not fit.
- Add a test that fails without your change.
- Add a line to «Unreleased» in [CHANGELOG.md](CHANGELOG.md), in the words of
  someone who uses the app.
- Never change a migration that is already on `main`; add a new one.

`main` on GitHub is a copy of the project's own server, where its CI runs, so
the checks do not start on a GitHub pull request, and it is not merged with the
button there. A maintainer brings an accepted change over, with you as its
author, and closes the pull request.

By contributing, you agree that your change is under the project's licence,
[AGPL-3.0](LICENSE).
