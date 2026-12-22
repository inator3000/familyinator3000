"""``0011_step_links_derived`` on archives with stored step links, on SQLite and
PostgreSQL: every link takes the derived shape (the child in its own parent's
family, the step-parent that parent's partner), nothing cited is lost, an imported
family the migration splits still goes whole with the undo, and the deploy log gets
one line of counts."""

from __future__ import annotations

import re
from pathlib import Path
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from sqlalchemy import event, make_url
from sqlalchemy.schema import CreateTable

import db.models  # noqa: F401  # registers every table on Base.metadata
from app.application.imports import writer
from app.application.name_forms import rules as name_form_rules
from db.base import Base
from tests.databases import database_bundle_on
from tests.family_support import member
from tests.gedcom_support import lines, run_worker, upload

ALEMBIC_INI = Path(__file__).resolve().parents[1] / "alembic.ini"
BEFORE = "0010_tree_cards"
# This migration itself: a later one must not change what is measured here.
AFTER = "0011_step_links_derived"
OLD_CHECK = "'adopted', 'step', 'foster'"


def _alembic(connection, action, revision: str) -> None:
    config = Config(str(ALEMBIC_INI))
    config.attributes["connection"] = connection
    action(config, revision)


def _sqlite_at_0010(engine) -> None:
    """Today's tables with the 0010 ``family_children`` CHECKs (``step`` allowed) and
    ``tree_settings`` without 0012's ``relation_language``, stamped."""

    children = Base.metadata.tables["family_children"]
    ddl = str(CreateTable(children).compile(dialect=engine.dialect))
    ddl, replaced = re.subn(r"'adopted', 'foster'", OLD_CHECK, ddl)
    assert replaced == 2
    tree_settings = Base.metadata.tables["tree_settings"]
    settings_ddl = str(CreateTable(tree_settings).compile(dialect=engine.dialect))
    kept = [line for line in settings_ddl.splitlines() if "relation_language" not in line]
    settings_ddl = re.sub(r",(\s*\))\s*$", r"\1", "\n".join(kept).rstrip())
    with engine.begin() as connection:
        Base.metadata.create_all(
            connection,
            tables=[
                t
                for t in Base.metadata.sorted_tables
                if t is not children and t is not tree_settings
            ],
        )
        connection.exec_driver_sql(settings_ddl)
        connection.exec_driver_sql(ddl)
        for index in children.indexes:
            index.create(connection)
        _alembic(connection, command.stamp, BEFORE)


@pytest.fixture(params=["sqlite", "postgresql"])
def database(request, tmp_path):
    """(sync engine, async URL) of a database at 0010."""

    if request.param == "sqlite":
        path = tmp_path / "migrate.db"
        engine = sa.create_engine(f"sqlite:///{path}")

        @event.listens_for(engine, "connect")
        def _foreign_keys(dbapi_connection, _record):
            dbapi_connection.execute("PRAGMA foreign_keys = ON")

        _sqlite_at_0010(engine)
        async_url = f"sqlite+aiosqlite:///{path}"
    else:
        url = make_url(request.getfixturevalue("postgres_database"))
        engine = sa.create_engine(url.set(drivername="postgresql+psycopg2"))
        with engine.begin() as connection:
            _alembic(connection, command.upgrade, BEFORE)
        async_url = url.set(drivername="postgresql+asyncpg").render_as_string(hide_password=False)
    try:
        yield engine, async_url
    finally:
        engine.dispose()


def _table(name: str, *columns: str) -> sa.TableClause:
    return sa.table(
        name,
        *(
            sa.column(column, sa.Uuid() if column == "id" or column.endswith("_id") else None)
            for column in columns
        ),
    )


class Archive:
    """Rows written the way the app before 0011 wrote them."""

    def __init__(self, connection) -> None:
        self.connection = connection
        self.workspace = uuid4()
        self._insert("workspaces", id=self.workspace, name="w", kind="shared")
        self.source = uuid4()
        self._insert("sources", id=self.source, workspace_id=self.workspace, number=1, title="Book")

    def _insert(self, table: str, **values) -> None:
        self.connection.execute(_table(table, *values).insert().values(**values))

    def person(self) -> UUID:
        person_id = uuid4()
        self._insert("people", id=person_id, workspace_id=self.workspace)
        return person_id

    def family(self, partner1=None, partner2=None, kind="married") -> UUID:
        family_id = uuid4()
        key = None
        if partner1 and partner2:
            low, high = sorted((str(partner1), str(partner2)))
            key = f"{low}:{high}"
        self._insert(
            "families",
            id=family_id,
            workspace_id=self.workspace,
            partner1_id=partner1,
            partner2_id=partner2,
            pair_key=key,
            kind=kind,
        )
        return family_id

    def child(self, family_id, child_id, relation1="birth", relation2="birth", position=0):
        self._insert(
            "family_children",
            family_id=family_id,
            child_id=child_id,
            workspace_id=self.workspace,
            position=position,
            relation1=relation1,
            relation2=relation2,
        )

    def cite_link(self, family_id, child_id) -> UUID:
        citation_id = uuid4()
        self._insert(
            "citations",
            id=citation_id,
            workspace_id=self.workspace,
            source_id=self.source,
            family_id=family_id,
            child_id=child_id,
        )
        return citation_id

    def marriage(self, family_id) -> None:
        event_id = uuid4()
        self._insert("events", id=event_id, workspace_id=self.workspace, type="marriage")
        self._insert(
            "event_participants",
            id=uuid4(),
            workspace_id=self.workspace,
            event_id=event_id,
            family_id=family_id,
            role="principal",
        )

    def cite_family(self, family_id) -> None:
        self._insert(
            "citations",
            id=uuid4(),
            workspace_id=self.workspace,
            source_id=self.source,
            family_id=family_id,
        )

    def photo(self, family_id) -> None:
        media_id = uuid4()
        self._insert(
            "media",
            id=media_id,
            workspace_id=self.workspace,
            kind="photo",
            title="Wedding",
            file_name="wedding.jpg",
            content_type="image/jpeg",
            size_bytes=10,
            sha256="0" * 64,
        )
        self._insert(
            "media_links",
            id=uuid4(),
            workspace_id=self.workspace,
            media_id=media_id,
            family_id=family_id,
            position=0,
        )

    def note(self, family_id) -> None:
        families = _table("families", "id", "note")
        self.connection.execute(
            families.update().where(families.c.id == family_id).values(note="Жили у Лубнах")
        )

    def stepmother_alone(self) -> tuple[UUID, UUID]:
        """A father with his child, his wife, and a family of the wife alone with
        that child as Step (derivable: the row goes, the family is left alone)."""

        father, stepmother, child = self.person(), self.person(), self.person()
        self.child(self.family(father, None, kind="unknown"), child)
        self.family(father, stepmother)
        alone = self.family(None, stepmother, kind="unknown")
        self.child(alone, child, "step", "step")
        return alone, stepmother


def _links(connection) -> dict[UUID, set[tuple[UUID, str, str]]]:
    found: dict = {}
    for family_id, child_id, relation1, relation2 in connection.execute(
        sa.select(
            sa.column("family_id", sa.Uuid()),
            sa.column("child_id", sa.Uuid()),
            sa.column("relation1"),
            sa.column("relation2"),
        ).select_from(sa.table("family_children"))
    ):
        found.setdefault(child_id, set()).add((family_id, relation1, relation2))
    return found


def _families(connection) -> dict[UUID, tuple[UUID | None, UUID | None]]:
    return {
        row[0]: (row[1], row[2])
        for row in connection.execute(
            sa.select(
                sa.column("id", sa.Uuid()),
                sa.column("partner1_id", sa.Uuid()),
                sa.column("partner2_id", sa.Uuid()),
            ).select_from(sa.table("families"))
        )
    }


def _citation(connection, citation_id) -> tuple:
    return connection.execute(
        sa.select(
            sa.column("family_id", sa.Uuid()),
            sa.column("child_id", sa.Uuid()),
            sa.column("person_id", sa.Uuid()),
        )
        .select_from(sa.table("citations"))
        .where(sa.column("id", sa.Uuid()) == citation_id)
    ).one()


def test_stored_step_links_take_the_derived_shape(database, capsys):
    engine, _url = database
    with engine.begin() as connection:
        a = Archive(connection)
        # (a) Ivan's son Petro was linked to Ivan and his second wife Oksana as Birth/Step.
        ivan, oksana, petro = a.person(), a.person(), a.person()
        second = a.family(ivan, oksana)
        a.child(second, petro, "birth", "step")
        petro_cited = a.cite_link(second, petro)
        # (a) Taras is already in Mykola and Hanna's family; Mykola's second marriage
        # to Vira also listed him, Birth/Step.
        mykola, hanna, vira, taras = a.person(), a.person(), a.person(), a.person()
        first = a.family(mykola, hanna)
        a.child(first, taras)
        remarried = a.family(mykola, vira)
        a.child(remarried, taras, "birth", "step")
        taras_cited = a.cite_link(remarried, taras)
        # (b) derivable: Iryna is Olena's daughter; Olena and her husband Bohdan added her
        # again with Child relation Step to both.
        olena, bohdan, iryna = a.person(), a.person(), a.person()
        olena_alone = a.family(None, olena, kind="unknown")
        a.child(olena_alone, iryna)
        couple = a.family(bohdan, olena)
        a.child(couple, iryna, "step", "step")
        iryna_cited = a.cite_link(couple, iryna)
        # (b) not derivable: Roman's only link is Step to Danylo and Zoia.
        danylo, zoia, roman = a.person(), a.person(), a.person()
        raised = a.family(danylo, zoia)
        a.child(raised, roman, "step", "step")
        # A lone step-parent (Add parent → Step), nobody else recorded: foster.
        lone, yarema = a.person(), a.person()
        lone_family = a.family(lone, None, kind="unknown")
        a.child(lone_family, yarema, "step", "step")
        # A lone step-parent who is the father's wife: derivable; the empty family goes,
        # its link's citation stays with the child.
        father, stepmother, lida = a.person(), a.person(), a.person()
        father_alone = a.family(father, None, kind="unknown")
        a.child(father_alone, lida)
        a.family(father, stepmother)
        step_alone = a.family(None, stepmother, kind="unknown")
        a.child(step_alone, lida, "step", "step")
        lida_cited = a.cite_link(step_alone, lida)
        # The same, but that family has a marriage event: it stays.
        nazar, kira, maksym = a.person(), a.person(), a.person()
        nazar_alone = a.family(nazar, None, kind="unknown")
        a.child(nazar_alone, maksym)
        a.family(nazar, kira)
        kira_alone = a.family(None, kira, kind="unknown")
        a.child(kira_alone, maksym, "step", "step")
        a.marriage(kira_alone)
        # Families the migration leaves alone with one partner but something of their
        # own: a child of hers, a citation, a photo, a note. All four stay.
        with_child, mother = a.stepmother_alone()
        own_son = a.person()
        a.child(with_child, own_son, position=1)
        with_citation, _ = a.stepmother_alone()
        a.cite_family(with_citation)
        with_photo, _ = a.stepmother_alone()
        a.photo(with_photo)
        with_note, _ = a.stepmother_alone()
        a.note(with_note)
        # Step to an empty slot.
        hryhorii, zakhar = a.person(), a.person()
        hryhorii_alone = a.family(hryhorii, None, kind="unknown")
        a.child(hryhorii_alone, zakhar, "birth", "step")

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    printed = capsys.readouterr().out
    assert (
        "0011 step links: moved 1, already there 1, derivable dropped 7, kept as foster 2, "
        "empty-slot fixed 8, families created 1, families deleted 1"
    ) in printed

    with engine.connect() as connection:
        links = _links(connection)
        families = _families(connection)
        # Petro: in a new family of Ivan alone; Ivan and Oksana stay a couple.
        ((petro_family, relation1, relation2),) = links[petro]
        assert families[petro_family] == (ivan, None)
        assert (relation1, relation2) == ("birth", "birth")
        assert families[second] == (ivan, oksana)
        assert _citation(connection, petro_cited) == (petro_family, petro, None)
        # Taras: only his birth family; the evidence moved there.
        assert links[taras] == {(first, "birth", "birth")}
        assert families[remarried] == (mykola, vira)
        assert _citation(connection, taras_cited) == (first, taras, None)
        # Iryna: the step row is gone, its citation on her link to her mother.
        assert links[iryna] == {(olena_alone, "birth", "birth")}
        assert _citation(connection, iryna_cited) == (olena_alone, iryna, None)
        # Roman and Yarema: raised by them, kept as foster.
        assert links[roman] == {(raised, "foster", "foster")}
        assert links[yarema] == {(lone_family, "foster", "birth")}
        # Lida: the step-only family is deleted; its citation is on Lida herself.
        assert links[lida] == {(father_alone, "birth", "birth")}
        assert step_alone not in families
        assert _citation(connection, lida_cited) == (None, None, lida)
        # Maksym: the step row goes, the family with the marriage stays.
        assert links[maksym] == {(nazar_alone, "birth", "birth")}
        assert families[kira_alone] == (None, kira)
        assert links[zakhar] == {(hryhorii_alone, "birth", "birth")}
        assert links[own_son] == {(with_child, "birth", "birth")}
        for kept in (with_child, with_citation, with_photo, with_note):
            assert kept in families
        assert families[with_child] == (None, mother)
        assert not any(
            "step" in (relation1, relation2)
            for found in links.values()
            for _family, relation1, relation2 in found
        )

    if engine.dialect.name == "postgresql":
        # The CHECK refuses step now; the downgrade gives it back.
        with pytest.raises(sa.exc.IntegrityError), engine.begin() as connection:
            connection.execute(
                sa.text("UPDATE family_children SET relation1 = 'step' WHERE child_id = :c"),
                {"c": zakhar},
            )
        with engine.begin() as connection:
            _alembic(connection, command.downgrade, BEFORE)
            connection.execute(
                sa.text("UPDATE family_children SET relation1 = 'step' WHERE child_id = :c"),
                {"c": zakhar},
            )


FTM = lines(
    "0 @I1@ INDI", "1 NAME Ivan /Hnatiuk/", "1 SEX M", "1 FAMS @F1@", "1 FAMS @F2@",
    "0 @I2@ INDI", "1 NAME Hanna /Hnatiuk/", "1 SEX F", "1 FAMS @F1@",
    "0 @I3@ INDI", "1 NAME Oksana /Hnatiuk/", "1 SEX F", "1 FAMS @F2@",
    "0 @I4@ INDI", "1 NAME Petro /Hnatiuk/", "1 SEX M", "1 FAMC @F1@", "1 FAMC @F2@",
    "0 @I5@ INDI", "1 NAME Marta /Hnatiuk/", "1 SEX F", "1 FAMC @F2@", "2 _FREL Natural",
    "2 _MREL Step", "2 SOUR @S1@", "3 PAGE p. 7",
    "0 @I6@ INDI", "1 NAME Lev /Hnatiuk/", "1 SEX M", "1 FAMC @F1@", "1 FAMC @F2@",
    "2 PEDI STEP",
    "0 @F1@ FAM", "1 HUSB @I1@", "1 WIFE @I2@", "1 CHIL @I4@", "1 CHIL @I6@",
    "0 @F2@ FAM", "1 HUSB @I1@", "1 WIFE @I3@", "1 MARR", "2 DATE 1950",
    "1 CHIL @I4@", "2 _FREL Natural", "2 _MREL Step",
    "1 CHIL @I5@", "2 _FREL Natural", "2 _MREL Step",
    "1 CHIL @I6@",
    "0 @S1@ SOUR", "1 TITL Parish book",
)  # fmt: skip


async def _no_rules(_db, _workspace_id) -> None:
    return None


# Today's sign-in writes each session's browser and how it signed in (0023) and
# /auth/me reads the account's preferences (0024); an account carries its admin
# columns, an invite its hint, and sign-up reads the instance settings and the
# account's picture (0026). On PostgreSQL at 0010 the member signs in with
# today's code, so those columns and tables are there for the import's run and
# go again before the upgrade to head brings them.
SESSION_COLUMNS = (
    ("user_agent", 512),
    ("ip_address", 64),
    ("auth_method", 16),
    ("auth_provider", 64),
)
TODAYS_COLUMNS = (
    ("users", "disabled_at", "TIMESTAMP WITH TIME ZONE"),
    ("users", "password_reset_hash", "VARCHAR(64)"),
    ("users", "password_reset_expires_at", "TIMESTAMP WITH TIME ZONE"),
    ("invite_codes", "code_hint", "VARCHAR(8)"),
    ("person_names", "call_name", "VARCHAR(200)"),
    ("people", "edited_at", "TIMESTAMP WITH TIME ZONE"),
    ("people", "edited_by_id", "UUID"),
    ("families", "edited_at", "TIMESTAMP WITH TIME ZONE"),
    ("families", "edited_by_id", "UUID"),
    ("places", "edited_at", "TIMESTAMP WITH TIME ZONE"),
    ("places", "edited_by_id", "UUID"),
    ("media", "edited_at", "TIMESTAMP WITH TIME ZONE"),
    ("media", "edited_by_id", "UUID"),
)
TODAYS_TABLES = ("user_preferences", "kit_settings", "user_avatars", "oidc_identities")


def _todays_sign_in(connection) -> None:
    for column, length in SESSION_COLUMNS:
        connection.exec_driver_sql(
            f"ALTER TABLE browser_sessions ADD COLUMN {column} VARCHAR({length})"
        )
    for table, column, kind in TODAYS_COLUMNS:
        connection.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")
    for table in TODAYS_TABLES:
        Base.metadata.tables[table].create(connection)


def _before_todays_sign_in(connection) -> None:
    for table in reversed(TODAYS_TABLES):
        Base.metadata.tables[table].drop(connection)
    for table, column, _kind in TODAYS_COLUMNS:
        connection.exec_driver_sql(f"ALTER TABLE {table} DROP COLUMN {column}")
    for column, _length in SESSION_COLUMNS:
        connection.exec_driver_sql(f"ALTER TABLE browser_sessions DROP COLUMN {column}")


@pytest.mark.asyncio
async def test_an_imported_family_split_by_the_migration_goes_with_the_undo(
    database, stores, monkeypatch
):
    engine, url = database
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            _todays_sign_in(connection)
    # The import as it ran before 0011: step links written as they came.
    monkeypatch.setattr(writer, "derive_step_links", lambda plans, _report: plans)
    # Nor did a new archive get name-form rules then (0013 brings their tables).
    monkeypatch.setattr(name_form_rules, "seed_workspace", _no_rules)
    async with database_bundle_on(url) as bundle:
        owner = await member(bundle, "importer")
        # (Not read back through today's API: it reads tables of later revisions.)
        status, job = await upload(owner, FTM.encode())
        assert status == 201, job
        await owner.ok("POST", f"/api/imports/{job['id']}/start")
        await run_worker(bundle, stores[1], stores[0])
    with engine.connect() as connection:
        assert (
            connection.execute(sa.text("SELECT status FROM gedcom_imports")).scalar_one() == "done"
        )
        stepped = [
            relations
            for found in _links(connection).values()
            for _family, *relations in found
            if "step" in relations
        ]
    assert len(stepped) == 3

    with engine.begin() as connection:
        _alembic(connection, command.upgrade, AFTER)
    with engine.connect() as connection:
        families = _families(connection)
        links = _links(connection)
        records = connection.execute(
            sa.select(
                sa.column("kind"),
                sa.column("record_id", sa.Uuid()),
                sa.column("part_id", sa.Uuid()),
            ).select_from(sa.table("gedcom_records"))
        ).all()
    # Marta now hangs from a family of Ivan alone, recorded under the import; the
    # record of her link (its kept _FREL/_MREL lines) follows it there.
    single = [fid for fid, partners in families.items() if None in partners]
    assert len(single) == 1
    assert ("family", single[0]) in {(kind, record) for kind, record, _part in records}
    ((marta, _family, *_relations),) = [
        (child, *link) for child, found in links.items() for link in found if link[0] == single[0]
    ]
    assert [part for kind, record, part in records if kind == "child" and record == marta] == [
        single[0]
    ]
    assert sum(len(found) for found in links.values()) == 3  # Petro, Lev in F1; Marta

    # The undo is today's code: it runs on today's schema (0014 brings merged_records;
    # the SQLite archive was built with every table of today).
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            _before_todays_sign_in(connection)
            _alembic(connection, command.upgrade, "head")
    async with database_bundle_on(url) as bundle:
        await owner.ok("POST", f"/api/imports/{job['id']}/undo")
        await run_worker(bundle, stores[1], stores[0])
        assert (await owner.ok("GET", f"/api/imports/{job['id']}"))["status"] == "undone"
    with engine.connect() as connection:
        left = {
            table: connection.execute(sa.text(f"SELECT count(*) FROM {table}")).scalar_one()
            for table in ("people", "families", "family_children", "citations", "sources")
        }
    assert left == dict.fromkeys(left, 0)
