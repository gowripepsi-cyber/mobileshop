"""Zero-dependency pure-Python .xlsx (OOXML) and .csv reader/writer utilities."""

import csv
import datetime
import os
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape as _xml_escape


_NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _clean_xml_text(val) -> str:
    s = "" if val is None else str(val)
    # Strip invalid XML 1.0 control characters
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s)
    return _xml_escape(s)


def _col_letter(idx_zero: int) -> str:
    res = ""
    n = idx_zero + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        res = chr(65 + rem) + res
    return res


def _col_index(cell_ref: str) -> int:
    m = re.match(r"^([A-Za-z]+)", cell_ref or "")
    if not m:
        return 0
    idx = 0
    for ch in m.group(1).upper():
        idx = idx * 26 + (ord(ch) - 64)
    return idx - 1


def _sanitize_sheet_name(name: str, used: set) -> str:
    cleaned = re.sub(r"[:\\/?*\[\]]", "_", str(name or "Sheet")).strip() or "Sheet"
    base = cleaned[:31]
    cand = base
    n = 2
    while cand.lower() in used:
        suffix = f"_{n}"
        cand = base[: 31 - len(suffix)] + suffix
        n += 1
    used.add(cand.lower())
    return cand


def dicts_to_sheet(sheet_name: str, dict_rows: list, fallback_headers: list = None):
    if dict_rows:
        headers = list(dict_rows[0].keys())
        rows = [[r.get(h, "") for h in headers] for r in dict_rows]
    else:
        headers = list(fallback_headers or [])
        rows = []
    return (sheet_name, headers, rows)


def write_csv(file_path: str, headers: list, rows: list):
    parent = os.path.dirname(os.path.abspath(file_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(file_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        if headers:
            writer.writerow(headers)
        for r in rows:
            writer.writerow(["" if v is None else v for v in r])


def write_xlsx(file_path: str, sheets: list, bold_first_row: bool = True):
    """Write a list of (sheet_name, headers, rows) tuples to a valid .xlsx workbook."""
    if not sheets:
        sheets = [("Sheet1", [], [])]
    parent = os.path.dirname(os.path.abspath(file_path))
    if parent:
        os.makedirs(parent, exist_ok=True)

    used_names = set()
    norm_sheets = []
    for name, headers, rows in sheets:
        sname = _sanitize_sheet_name(name, used_names)
        norm_sheets.append((sname, list(headers or []), list(rows or [])))

    content_types = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">',
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>',
        '<Default Extension="xml" ContentType="application/xml"/>',
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
    ]
    for i in range(1, len(norm_sheets) + 1):
        content_types.append(
            f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
            f'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        )
    content_types.append("</Types>")

    rels_root = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    )

    wb_sheets = []
    wb_rels = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">',
    ]
    for i, (sname, _, _) in enumerate(norm_sheets, start=1):
        wb_sheets.append(f'<sheet name="{_xml_escape(sname)}" sheetId="{i}" r:id="rId{i}"/>')
        wb_rels.append(
            f'<Relationship Id="rId{i}" '
            f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            f'Target="worksheets/sheet{i}.xml"/>'
        )
    wb_rels.append(
        f'<Relationship Id="rId{len(norm_sheets) + 1}" '
        f'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        f'Target="styles.xml"/>'
    )
    wb_rels.append("</Relationships>")

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{_NS_MAIN}" xmlns:r="{_NS_REL}">'
        f'<sheets>{"".join(wb_sheets)}</sheets>'
        '</workbook>'
    )

    # Style 0 = normal, Style 1 = bold dark header with slate fill
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<styleSheet xmlns="{_NS_MAIN}">'
        '<fonts count="2">'
        '<font><sz val="10"/><name val="Calibri"/></font>'
        '<font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
        '</fonts>'
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF1E293B"/></patternFill></fill>'
        '</fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
        '</cellXfs>'
        '</styleSheet>'
    )

    def _build_sheet_xml(headers, rows):
        all_rows = []
        if headers:
            all_rows.append(headers)
        all_rows.extend(rows)

        col_widths = {}
        row_xml_parts = []
        for r_idx, row_vals in enumerate(all_rows, start=1):
            cells = []
            is_hdr = bold_first_row and bool(headers) and r_idx == 1
            style_attr = ' s="1"' if is_hdr else ""
            for c_idx, val in enumerate(row_vals):
                ref = f"{_col_letter(c_idx)}{r_idx}"
                if isinstance(val, (datetime.date, datetime.datetime)):
                    val = val.strftime("%Y-%m-%d")
                if val is None:
                    val = ""
                txt_len = len(str(val))
                col_widths[c_idx] = min(45, max(col_widths.get(c_idx, 10), txt_len + 3))
                if not is_hdr and isinstance(val, (int, float)) and not isinstance(val, bool):
                    cells.append(f'<c r="{ref}" t="n"><v>{val}</v></c>')
                else:
                    cells.append(f'<c r="{ref}"{style_attr} t="inlineStr"><is><t>{_clean_xml_text(val)}</t></is></c>')
            row_xml_parts.append(f'<row r="{r_idx}">{"".join(cells)}</row>')

        cols_xml = ""
        if col_widths:
            c_defs = "".join(
                f'<col min="{c + 1}" max="{c + 1}" width="{w}" customWidth="1"/>'
                for c, w in sorted(col_widths.items())
            )
            cols_xml = f"<cols>{c_defs}</cols>"

        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<worksheet xmlns="{_NS_MAIN}">'
            f"{cols_xml}<sheetData>{''.join(row_xml_parts)}</sheetData></worksheet>"
        )

    with zipfile.ZipFile(file_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", "".join(content_types))
        zf.writestr("_rels/.rels", rels_root)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", "".join(wb_rels))
        zf.writestr("xl/styles.xml", styles_xml)
        for i, (_, headers, rows) in enumerate(norm_sheets, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", _build_sheet_xml(headers, rows))


def write_xlsx_dicts(file_path: str, dict_sheets: list):
    """Write a list of (sheet_name, list_of_dicts[, fallback_headers]) items to .xlsx."""
    converted = []
    for item in dict_sheets:
        if len(item) == 3:
            converted.append(dicts_to_sheet(item[0], item[1], item[2]))
        else:
            converted.append(dicts_to_sheet(item[0], item[1]))
    write_xlsx(file_path, converted)


def read_spreadsheet_dicts(file_path: str):
    """Read a .csv or .xlsx file into (headers, list_of_row_dicts) without pandas/openpyxl."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".csv":
        for enc in ("utf-8-sig", "utf-8", "cp1252"):
            try:
                with open(file_path, "r", newline="", encoding=enc) as f:
                    reader = csv.DictReader(f)
                    headers = list(reader.fieldnames or [])
                    rows = [dict(r) for r in reader]
                    return headers, rows
            except UnicodeDecodeError:
                continue
        raise ValueError("Unable to decode CSV file encoding.")

    if ext == ".xls":
        raise ValueError("Legacy .xls binary format is not supported without pandas/xlrd. Please save the file as .xlsx or .csv.")

    if ext != ".xlsx":
        raise ValueError(f"Unsupported file extension: {ext}")

    with zipfile.ZipFile(file_path, "r") as zf:
        names = set(zf.namelist())
        shared_strings = []
        if "xl/sharedStrings.xml" in names:
            ss_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in ss_root.findall(f"{{{_NS_MAIN}}}si"):
                parts = [t.text or "" for t in si.iter(f"{{{_NS_MAIN}}}t")]
                shared_strings.append("".join(parts))

        sheet_target = "xl/worksheets/sheet1.xml"
        if sheet_target not in names:
            ws_files = sorted(n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
            if not ws_files:
                raise ValueError("No worksheet found inside .xlsx archive.")
            sheet_target = ws_files[0]

        ws_root = ET.fromstring(zf.read(sheet_target))
        raw_rows = []
        max_col = 0
        for row_el in ws_root.findall(f".//{{{_NS_MAIN}}}sheetData/{{{_NS_MAIN}}}row"):
            row_map = {}
            for c_el in row_el.findall(f"{{{_NS_MAIN}}}c"):
                ref = c_el.attrib.get("r", "")
                c_idx = _col_index(ref) if ref else len(row_map)
                c_type = c_el.attrib.get("t", "")
                val = ""
                if c_type == "inlineStr":
                    is_el = c_el.find(f"{{{_NS_MAIN}}}is")
                    if is_el is not None:
                        val = "".join(t.text or "" for t in is_el.iter(f"{{{_NS_MAIN}}}t"))
                else:
                    v_el = c_el.find(f"{{{_NS_MAIN}}}v")
                    if v_el is not None and v_el.text is not None:
                        if c_type == "s":
                            s_idx = int(v_el.text)
                            val = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                        elif c_type == "b":
                            val = "TRUE" if v_el.text == "1" else "FALSE"
                        else:
                            val = v_el.text
                row_map[c_idx] = val
                if c_idx + 1 > max_col:
                    max_col = c_idx + 1
            if any(str(v).strip() != "" for v in row_map.values()):
                raw_rows.append(row_map)

    if not raw_rows:
        return [], []

    hdr_map = raw_rows[0]
    headers = [str(hdr_map.get(c, f"Col{c+1}") or f"Col{c+1}").strip() for c in range(max_col)]
    rows = []
    for r_map in raw_rows[1:]:
        d = {headers[c]: r_map.get(c, "") for c in range(max_col)}
        rows.append(d)
    return headers, rows
