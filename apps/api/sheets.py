import base64
import csv
import io
import zipfile

from defusedxml.ElementTree import fromstring
from fastapi import HTTPException
from openpyxl import Workbook, load_workbook


def template(columns):
    book = Workbook()
    book.remove(book.active)
    for name, headers in columns.items():
        book.create_sheet(name).append(headers.split())
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def spreadsheet(encoded, columns, delimiter):
    try:
        stream = io.BytesIO(base64.b64decode(encoded, validate=True))
        with zipfile.ZipFile(stream) as archive:
            entries = archive.infolist()
            if len(entries) > 128 or sum(x.file_size for x in entries) > 6000000:
                raise ValueError
            for entry in entries:
                name = entry.filename.lower()
                if not name.endswith((".xml", ".rels", "/")) or "externallinks" in name:
                    raise ValueError
                if name.endswith(".rels"):
                    for link in fromstring(archive.read(entry)):
                        if link.get("TargetMode", "").lower() == "external":
                            raise ValueError
                if (
                    name == "[content_types].xml"
                    and b"macroenabled" in archive.read(entry).lower()
                ):
                    raise ValueError
        book = load_workbook(stream, read_only=True, keep_links=False)
        try:
            if columns is not None and not set(book.sheetnames) <= set(columns):
                raise ValueError
            for sheet in book:
                out = io.StringIO()
                writer = csv.writer(out, delimiter=delimiter)
                if (sheet.max_column or 0) > 64 or (sheet.max_row or 0) > 5001:
                    raise ValueError
                for n, row in enumerate(sheet.iter_rows(max_row=5002, max_col=65), 1):
                    if not any(x.value is not None for x in row):
                        writer.writerow([])
                        continue
                    if (
                        n > 5001
                        or row[-1].value is not None
                        or any(x.data_type == "f" for x in row)
                    ):
                        raise ValueError
                    cells = ["" if x.value is None else str(x.value) for x in row]
                    while cells and not cells[-1]:
                        cells.pop()
                    writer.writerow(cells)
                yield sheet.title + ".csv", out.getvalue()
        finally:
            book.close()
    except Exception as error:
        raise HTTPException(
            422,
            "Проверьте XLSX. Разрешены только таблицы шаблона без формул, макросов и внешних ссылок",
        ) from error
