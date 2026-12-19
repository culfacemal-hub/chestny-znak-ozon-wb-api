"""Разбор кода маркировки «Честного знака» (GS1): GTIN, серийный номер, криптохвост.

Код со сканера выглядит так (GS — невидимый символ 0x1D):
    01 04601234567890 21 5Abc!De <GS> 91 EE10 <GS> 92 <криптоподпись 44 символа>

* 01 — GTIN (14 цифр), 21 — серийный номер (у БАД, лекарств, косметики — 6–13 символов);
* 91 — ключ проверки, 92 — криптоподпись (криптохвост);
* КИ (код идентификации) — это «01+GTIN+21+серийник» без криптохвоста. Именно КИ уходит
  в документы ГИС МТ (вывод из оборота, возврат), а целиком код — в DataMatrix на этикетке.

Сканеры часто теряют GS или подменяют его на «\\x1d», «<GS>», «\\u001d», «(GS)». normalize() это чинит.
"""
import re

GS = "\x1d"
_GS_ALIASES = ("\\x1d", "\\u001d", "<GS>", "(GS)", "{GS}", "␝", "\u241d")


def normalize(raw):
    text = str(raw or "").strip()
    for alias in _GS_ALIASES:
        text = text.replace(alias, GS)
    if text.startswith("]d2") or text.startswith("]C1"):  # префикс символики у некоторых сканеров
        text = text[3:]
    return text


def gtin_check_digit(body13):
    """Контрольная цифра GTIN-14 по первым 13 цифрам."""
    total = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(reversed(body13)))
    return str((10 - total % 10) % 10)


def gtin_valid(gtin):
    gtin = str(gtin)
    if len(gtin) == 13:
        gtin = "0" + gtin
    return bool(re.fullmatch(r"\d{14}", gtin)) and gtin_check_digit(gtin[:13]) == gtin[13]


def parse(raw, serial_len=None):
    """Код → {"gtin", "serial", "key91", "crypto92", "cis"}. ValueError, если это не код маркировки.

    serial_len нужен, когда сканер потерял GS: тогда граница серийника определяется длиной
    (13 у БАД/лекарств, 6 у табака, 13 у обуви и одежды — смотрите правила вашей товарной группы)."""
    text = normalize(raw)
    if not text.startswith("01") or len(text) < 18:
        raise ValueError("Код маркировки начинается с 01 и GTIN из 14 цифр")
    gtin = text[2:16]
    if not gtin_valid(gtin):
        raise ValueError(f"Неверная контрольная цифра GTIN {gtin}")
    if text[16:18] != "21":
        raise ValueError("После GTIN ожидается 21 и серийный номер")
    rest = text[18:]
    parts = rest.split(GS)
    serial = parts[0]
    tail = parts[1:]
    if len(parts) == 1 and serial_len:  # GS потерян — режем по длине
        serial, glued = rest[:serial_len], rest[serial_len:]
        tail = [glued[:6], glued[6:]] if glued.startswith("91") else ([glued] if glued else [])
    out = {"gtin": gtin, "serial": serial, "key91": "", "crypto92": ""}
    for part in tail:
        if part.startswith("91"):
            out["key91"] = part[2:]
        elif part.startswith("92"):
            out["crypto92"] = part[2:]
    out["cis"] = "01" + gtin + "21" + serial
    return out


def cis(raw, serial_len=None):
    """Только КИ (без криптохвоста) — то, что принимает True API в документах."""
    return parse(raw, serial_len)["cis"]


def full_code(gtin, serial, key91="", crypto92=""):
    """Собрать полный код для печати DataMatrix из частей (например, из CSV выгрузки СУЗ)."""
    code = "01" + gtin + "21" + serial
    if key91:
        code += GS + "91" + key91
    if crypto92:
        code += GS + "92" + crypto92
    return code
