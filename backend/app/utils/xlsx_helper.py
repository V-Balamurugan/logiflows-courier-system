"""Cross-platform Excel (.xlsx) reader & writer with openpyxl support and pure-stdlib OOXML fallback."""
from __future__ import annotations

import io
from typing import Any, Dict, List, Sequence
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as xml_escape
import zipfile


def _col_letter(idx: int) -> str:
    res = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def _col_index_from_ref(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - 64)
    return max(0, idx - 1)


def write_xlsx_bytes(headers: Sequence[str], rows: Sequence[Sequence[Any]], sheet_name: str = "Sheet1") -> bytes:
    """Serialize tabular headers and rows to an .xlsx workbook."""
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = sheet_name[:31] or "Sheet1"
        ws.append([str(h) for h in headers])
        for row in rows:
            ws.append(["" if v is None else v for v in row])
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()
    except ImportError:
        pass

    safe_sheet = xml_escape((sheet_name or "Sheet1")[:31])
    all_rows: List[List[Any]] = [list(headers)] + [list(r) for r in rows]
    sheet_rows_xml: List[str] = []
    for r_idx, row in enumerate(all_rows, start=1):
        cells_xml: List[str] = []
        for c_idx, val in enumerate(row):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cells_xml.append(f'<c r="{ref}" t="n"><v>{val}</v></c>')
            else:
                txt = xml_escape("" if val is None else str(val))
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{txt}</t></is></c>')
        sheet_rows_xml.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_rows_xml)}</sheetData>'
        '</worksheet>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/relationships">'
        f'<sheets><sheet name="{safe_sheet}" sheetId="1" r:id="rId1"/></sheets>'
        '</workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )
    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '</Relationships>'
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '</Types>'
    )

    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return out.getvalue()


def read_xlsx_rows(raw_bytes: bytes) -> List[Dict[str, str]]:
    """Parse the first worksheet of an .xlsx file into a list of header-keyed dictionaries."""
    try:
        import openpyxl  # type: ignore

        wb = openpyxl.load_workbook(io.BytesIO(raw_bytes), read_only=True, data_only=True)
        ws = wb.active
        it = ws.iter_rows(values_only=True)
        header_raw = next(it, None)
        if not header_raw:
            return []
        headers = [str(h or "").strip() for h in header_raw]
        records: List[Dict[str, str]] = []
        for row in it:
            if row is None or all(v is None or str(v).strip() == "" for v in row):
                continue
            item: Dict[str, str] = {}
            for idx, h in enumerate(headers):
                if not h:
                    continue
                val = row[idx] if idx < len(row) else ""
                item[h] = "" if val is None else str(val).strip()
            records.append(item)
        return records
    except ImportError:
        pass

    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        shared_strings: List[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            root_ss = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in root_ss.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}si"):
                parts = [
                    (t.text or "")
                    for t in si.findall(".//{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t")
                ]
                shared_strings.append("".join(parts))

        sheet_candidates = sorted(
            n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")
        )
        if not sheet_candidates:
            return []
        root = ET.fromstring(zf.read(sheet_candidates[0]))
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        parsed_rows: List[List[str]] = []
        for row_el in root.findall(f".//{ns}row"):
            row_map: Dict[int, str] = {}
            max_idx = -1
            for c_el in row_el.findall(f"{ns}c"):
                ref = c_el.attrib.get("r", "")
                c_idx = _col_index_from_ref(ref) if ref else (max_idx + 1)
                max_idx = max(max_idx, c_idx)
                ctype = c_el.attrib.get("t", "")
                val_txt = ""
                if ctype == "inlineStr":
                    t_el = c_el.find(f".//{ns}t")
                    val_txt = (t_el.text or "") if t_el is not None else ""
                else:
                    v_el = c_el.find(f"{ns}v")
                    raw_v = (v_el.text or "") if v_el is not None else ""
                    if ctype == "s" and raw_v.isdigit():
                        s_idx = int(raw_v)
                        val_txt = shared_strings[s_idx] if s_idx < len(shared_strings) else ""
                    else:
                        val_txt = raw_v
                row_map[c_idx] = val_txt.strip()
            if max_idx >= 0:
                parsed_rows.append([row_map.get(i, "") for i in range(max_idx + 1)])

        if not parsed_rows:
            return []
        headers = [h.strip() for h in parsed_rows[0]]
        records = []
        for row in parsed_rows[1:]:
            if not any(cell.strip() for cell in row):
                continue
            item = {
                h: (row[i] if i < len(row) else "").strip()
                for i, h in enumerate(headers)
                if h
            }
            records.append(item)
        return records
