"""GEDCOM files for the import tests and the steps a client takes with them."""

from __future__ import annotations

import io
import zipfile
from io import BytesIO
from pathlib import Path

from inator_backend_kit import AsyncSessionBundle
from PIL import Image

from app.application.imports import runner
from app.ports.files import FileLimits
from app.ports.imports import ImportLimits
from tests.app_http import app_request_raw
from tests.family_support import Member

FIXTURES = Path(__file__).parent / "fixtures" / "gedcom"

LIMITS = ImportLimits(
    max_bytes=64 * 1024 * 1024,
    max_gedcom_bytes=16 * 1024 * 1024,
    max_entries=500,
    max_lines=400_000,
    max_records=50_000,
)
FILE_LIMITS = FileLimits(max_bytes=25 * 1024 * 1024, media_max=20000, upload_files_max=10)


def ftb_text(photo_path: str = r"C:\Users\Olha\Pictures\Родина\mykola.jpg") -> str:
    """A Family Tree Builder–style 5.5.1 file: _UID / _UPD, _MARNM, a
    Windows media path, Cyrillic names, the 1921 / 1923 birth conflict and
    a Julian date."""

    return f"""0 HEAD
1 SOUR FTB
2 NAME MyHeritage Family Tree Builder
2 VERS 8.0.0.8651
1 DEST MYHERITAGE
1 DATE 20 OCT 2026
1 GEDC
2 VERS 5.5.1
2 FORM LINEAGE-LINKED
1 CHAR {{CHAR}}
1 LANG Ukrainian
1 _PROJECT_GUID ABCDEF0123
0 @I1@ INDI
1 _UPD 20 OCT 2026 10:11:12 GMT +0300
1 NAME Микола Петрович /Коваленко/
2 GIVN Микола Петрович
2 SURN Коваленко
1 SEX M
1 BIRT
2 DATE 14 MAY 1921
2 PLAC Великі Сорочинці, Миргородський повіт, Полтавська губернія
3 MAP
4 LATI N50.0167
4 LONG E33.9500
2 SOUR @S1@
3 PAGE арк. 12, запис 34
3 QUAY 3
3 DATA
4 TEXT Народився Микола, син Петра
1 BIRT
2 DATE 1923
2 SOUR @S2@
3 PAGE с. 5
1 OCCU Учитель
2 DATE FROM 1945 TO 1981
1 DEAT
2 DATE 3 MAR 1994
2 CAUS серце
1 OBJE
2 FORM jpg
2 FILE {photo_path}
2 TITL Микола, 1950
2 _PRIM Y
2 _POSITION 40 20 140 140
1 FAMC @F1@
1 FAMS @F2@
1 NOTE Учителював у Сорочинцях понад тридцять років.
2 CONT Любив бджіл.
1 _UID 6A1D1F0C1D0B4AF1B8E3C3A2B1F00001
1 RIN MH:I1
0 @I2@ INDI
1 NAME Петро /Коваленко/
1 SEX M
1 BIRT
2 DATE @#DJULIAN@ 21 FEB 1894
2 PLAC Великі Сорочинці, Миргородський повіт, Полтавська губернія
1 DEAT
2 DATE ABT 1941
1 FAMS @F1@
1 _UID 6A1D1F0C1D0B4AF1B8E3C3A2B1F00002
0 @I3@ INDI
1 NAME Параскевія /Шевченко/
2 _MARNM Коваленко
1 SEX F
1 BIRT
2 DATE BET 1895 AND 1897
1 FAMS @F1@
1 _UID 6A1D1F0C1D0B4AF1B8E3C3A2B1F00003
0 @I4@ INDI
1 NAME Ганна Іванівна /Ковальчук/
1 SEX F
1 BIRT
2 DATE 2 FEB 1925
1 FAMS @F2@
0 @I5@ INDI
1 NAME Олег /Коваленко/
1 SEX M
1 BIRT
2 DATE 1952
1 FAMC @F2@
2 PEDI adopted
0 @F1@ FAM
1 HUSB @I2@
1 WIFE @I3@
1 CHIL @I1@
1 MARR
2 DATE 1919
2 PLAC Великі Сорочинці, Миргородський повіт, Полтавська губернія
1 _UID F0000001
0 @F2@ FAM
1 HUSB @I1@
1 WIFE @I4@
1 CHIL @I5@
1 MARR
2 DATE 12 JUN 1948
1 _UPD 20 OCT 2026 10:11:12 GMT +0300
0 @S1@ SOUR
1 TITL Метрична книга Преображенської церкви, 1921
1 AUTH Преображенська церква
1 REPO @R1@
2 CALN Ф. 1011, оп. 2, спр. 451
0 @S2@ SOUR
1 TITL Перепис 1926 року
0 @R1@ REPO
1 NAME Державний архів Полтавської області
1 ADDR Полтава
0 @SUB1@ SUBM
1 NAME Ольга Коваленко
0 TRLR
"""


def ftb_bytes(char: str = "UTF-8", encoding: str = "utf-8", **kwargs) -> bytes:
    return ftb_text(**kwargs).replace("{CHAR}", char).replace("\n", "\r\n").encode(encoding)


def zipped(members: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return buffer.getvalue()


async def upload(member: Member, data: bytes, name: str = "family.ged") -> tuple[int, dict]:
    import json

    status, _headers, body = await app_request_raw(
        "POST",
        f"/api/imports/gedcom?name={name}",
        body=data,
        content_type="application/octet-stream",
        headers={
            "authorization": f"Bearer {member.token}",
            **({"x-workspace-id": member.workspace} if member.workspace is not None else {}),
        },
        client_host=member.host,
    )
    return status, json.loads(body) if body else {}


async def run_worker(database: AsyncSessionBundle, archives, store) -> int:
    """Run queued jobs until none waits; how many ran."""

    ran = 0
    while await runner.run_next(database.session_factory, archives, store, FILE_LIMITS, LIMITS):
        ran += 1
        assert ran < 50
    return ran


def photo(width: int = 400, height: int = 300) -> bytes:
    buffer = BytesIO()
    Image.new("RGB", (width, height), (120, 90, 60)).save(buffer, "JPEG")
    return buffer.getvalue()


async def imported(owner: Member, api_database, stores, data: bytes, name="family.ged") -> dict:
    status, job = await upload(owner, data, name)
    assert status == 201, job
    await owner.ok("POST", f"/api/imports/{job['id']}/start")
    await run_worker(api_database, stores[1], stores[0])
    return await owner.ok("GET", f"/api/imports/{job['id']}")


def lines(*rows: str, version: str = "5.5.1", char: str = "UTF-8") -> str:
    head = f"0 HEAD\n1 GEDC\n2 VERS {version}\n1 CHAR {char}\n"
    return head + "\n".join(rows) + "\n0 TRLR\n"


def ansel_bytes(text: str) -> bytes:
    """``text`` in ANSEL: each combining mark before its letter, as GEDCOM 5.5 writes it."""

    import unicodedata

    from app.domain.gedcom import ansel

    spacing = {char: byte for byte, char in ansel.SPACING.items() if not 0xCD <= byte <= 0xCE}
    marks = {char: byte for byte, char in ansel.COMBINING.items()}
    out = bytearray()
    for char in unicodedata.normalize("NFC", text):
        if ord(char) < 0x80:
            out.append(ord(char))
        elif char in spacing:
            out.append(spacing[char])
        else:
            base, *combining = unicodedata.normalize("NFD", char)
            out.extend(marks[mark] for mark in combining)
            out.extend(base.encode("ascii"))
    return bytes(out)


def fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")
