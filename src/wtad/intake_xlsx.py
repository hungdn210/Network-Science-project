"""Read the first worksheet of an Excel return without spreadsheet dependencies."""

import posixpath
import re
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile


def _string(element):
    # A string can be plain text or formatted runs. Phonetic annotations are separate.
    return "".join(node.text or "" for tag in ("{*}t", "{*}r/{*}t") for node in element.findall(tag))


def _member(relationship):
    if relationship.get("TargetMode") == "External":
        raise ValueError
    target = relationship.attrib["Target"]
    return posixpath.normpath(target.lstrip("/") if target.startswith("/") else "xl/" + target)


def _column(reference):
    match = re.fullmatch(r"([A-Z]{1,3})[1-9][0-9]*", reference)
    if not match:
        raise ValueError
    column = 0
    for letter in match[1]:
        column = column * 26 + ord(letter) - ord("A") + 1
    return column - 1


def _sheet_rows(sheet, shared):
    for row in sheet.findall("{*}sheetData/{*}row"):
        values = []
        for cell in row.findall("{*}c"):
            reference = cell.get("r")
            column = _column(reference) if reference else len(values)
            if column < len(values):
                raise ValueError
            values.extend([""] * (column - len(values)))
            kind = cell.get("t")
            value = cell.findtext("{*}v", "")
            if kind == "inlineStr":
                inline = cell.find("{*}is")
                value = _string(inline) if inline is not None else ""
            elif kind == "s":
                if not value.isdecimal():
                    raise ValueError
                value = shared[int(value)]
            values.append(value)
        if any(values):
            yield values


def read_xlsx(path):
    try:
        with ZipFile(path) as workbook:
            book = ET.fromstring(workbook.read("xl/workbook.xml"))
            first = book.find("{*}sheets/{*}sheet")
            identifier = next(key for key in first.attrib if key.endswith("}id")) if first is not None else ""
            links = ET.fromstring(workbook.read("xl/_rels/workbook.xml.rels"))
            relationship = next(link for link in links if link.get("Id") == first.attrib[identifier])
            if not relationship.get("Type", "").endswith("/worksheet"):
                raise ValueError
            strings = next((link for link in links if link.get("Type", "").endswith("/sharedStrings")), None)
            shared = [] if strings is None else [
                _string(item) for item in ET.fromstring(workbook.read(_member(strings))).findall("{*}si")]
            sheet = ET.fromstring(workbook.read(_member(relationship)))
            if sheet.find("{*}sheetData") is None:
                raise ValueError
            return list(_sheet_rows(sheet, shared))
    except (BadZipFile, ET.ParseError, IndexError, KeyError, RuntimeError, StopIteration, ValueError):
        raise ValueError("Unreadable XLSX first worksheet. Request a CSV UTF-8 export.") from None
