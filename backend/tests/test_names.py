"""Names across scripts: transliteration, the search key and the script."""

from __future__ import annotations

from app.domain import names


def test_kmu_2010_transliteration():
    cases = {
        "Коваленко": "Kovalenko",
        "Ганна": "Hanna",
        "Шевчук": "Shevchuk",
        "Микола Петрович": "Mykola Petrovych",
        "Щербина": "Shcherbyna",
        "Єфименко": "Yefymenko",
        "Андрієнко": "Andriienko",
        "Їжакевич": "Yizhakevych",
        "Юрій": "Yurii",
        "Згурський": "Zghurskyi",
        "Ґалаґан": "Galagan",
        "Мар'яна": "Mariana",
    }
    for cyrillic, latin in cases.items():
        assert names.transliterate(cyrillic.casefold()) == latin.casefold(), cyrillic


def test_search_key_matches_either_script_and_no_accents():
    key = names.search_key(["Ганна", "Іванівна", "Шевчук", None])
    for query in ("Ганна", "hanna", "SHEVCHUK", "іванівна", "ivanivna"):
        assert any(form in key for form in names.search_forms(query)), query
    latin = names.search_key(["Paraskeviia", None, None, None])
    assert any(form in latin for form in names.search_forms("Paraskevìia"))
    assert any(form in latin for form in names.search_forms("Параскевія"))


def test_script_of_a_name():
    assert names.script(["Hanna", "Shevchuk"]) == "latin"
    assert names.script(["Ганна", "Шевчук"]) == "cyrillic"
    assert names.script(["Николай", "Петровичъ"]) == "cyrillic"
    assert names.script(["Χρήστος"]) == "other"


def test_display_and_sort_forms():
    assert names.full_name("Mykola", "Petrovych", "Kovalenko") == "Mykola Petrovych Kovalenko"
    assert names.full_name(None, None, None) == "Unknown"
    assert names.sort_key("Коваленко") == names.sort_key("Kovalenko")
