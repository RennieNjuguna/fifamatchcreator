import io
import unicodedata
import zipfile
from typing import List
from xml.sax.saxutils import escape as xml_escape

from generator.models import Fixture, League
from generator.services.league import (
    calculate_league_standings,
    calculate_league_statistics,
)


def _col_letter(idx: int) -> str:
    """Convert 1-based column index to Excel column letters (1 -> A, 27 -> AA)."""
    letters = []
    while idx > 0:
        idx, rem = divmod(idx - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _build_sheet_xml(rows: List[List[object]]) -> str:
    lines = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
        "<sheetData>",
    ]
    for r_idx, row in enumerate(rows, start=1):
        style_attr = ' s="1"' if r_idx == 1 else ""
        lines.append(f'<row r="{r_idx}">')
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if val is None or val == "":
                continue
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                lines.append(f'<c r="{ref}"{style_attr}><v>{val}</v></c>')
            else:
                text = xml_escape(str(val))
                lines.append(
                    f'<c r="{ref}" t="inlineStr"{style_attr}><is><t>{text}</t></is></c>'
                )
        lines.append("</row>")
    lines.append("</sheetData></worksheet>")
    return "".join(lines)


def export_league_xlsx(league: League) -> bytes:
    """Generate a valid multi-sheet Excel (.xlsx) workbook with zero external dependencies."""
    participants = list(league.participants.select_related("team").order_by("seed_order", "id"))
    fixtures = list(
        league.fixtures.select_related("home_team", "away_team").order_by(
            "round_number", "sort_order", "id"
        )
    )
    standings = calculate_league_standings(
        league, participants=participants, fixtures=fixtures
    )
    stats = calculate_league_statistics(league, standings=standings, fixtures=fixtures)

    standings_rows: List[List[object]] = [
        ["Pos", "Team", "Country", "Division", "Stars", "P", "W", "D", "L", "GF", "GA", "GD", "Pts"]
    ]
    for row in standings:
        t = row["team"]
        standings_rows.append(
            [
                row["position"],
                t["name"],
                t["country"],
                t["division"],
                float(t["strength"]),
                row["played"],
                row["won"],
                row["drawn"],
                row["lost"],
                row["gf"],
                row["ga"],
                row["gd"],
                row["points"],
            ]
        )

    fixtures_rows: List[List[object]] = [
        ["Round", "Leg", "Home Team", "Home Score", "Away Score", "Away Team", "Status", "Match Date"]
    ]
    for fx in fixtures:
        fixtures_rows.append(
            [
                fx.round_number,
                fx.leg,
                fx.home_team.name,
                fx.home_score if fx.home_score is not None else "",
                fx.away_score if fx.away_score is not None else "",
                fx.away_team.name,
                fx.get_status_display(),
                fx.match_date.strftime("%Y-%m-%d %H:%M") if fx.match_date else "",
            ]
        )

    overview_rows: List[List[object]] = [
        ["Metric", "Value"],
        ["League Name", league.name],
        ["Format", league.format_label],
        ["Gender", league.gender_label],
        ["Team Type", league.team_type_label],
        ["Star Rating Range", f"{league.min_strength:.1f} - {league.max_strength:.1f}"],
        ["Status", league.status_label],
        ["Points Config (W/D/L)", f"{league.win_points}/{league.draw_points}/{league.loss_points}"],
        ["Tie-Breaker", league.tie_breaker_label],
        ["Total Fixtures", stats["total_fixtures"]],
        ["Completed Matches", stats["completed_matches"]],
        ["Remaining Matches", stats["remaining_matches"]],
        ["Completion %", f"{stats['completion_percentage']}%"],
        ["Total Goals", stats["total_goals"]],
        ["Average Goals / Match", stats["average_goals_display"]],
    ]

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet2.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet3.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        "<sheets>"
        '<sheet name="Standings" sheetId="1" r:id="rId1"/>'
        '<sheet name="Fixtures" sheetId="2" r:id="rId2"/>'
        '<sheet name="Overview" sheetId="3" r:id="rId3"/>'
        "</sheets></workbook>"
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet2.xml"/>'
        '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet3.xml"/>'
        '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        "</Relationships>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><name val="Calibri"/></font>'
        "</fonts>"
        '<fills count="2"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
        "</cellXfs>"
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        "</styleSheet>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/worksheets/sheet1.xml", _build_sheet_xml(standings_rows))
        zf.writestr("xl/worksheets/sheet2.xml", _build_sheet_xml(fixtures_rows))
        zf.writestr("xl/worksheets/sheet3.xml", _build_sheet_xml(overview_rows))
    return buf.getvalue()


def _pdf_safe_text(text: str) -> str:
    """Encode text safely for PDF Type1 Helvetica WinAnsiEncoding."""
    raw = str(text or "")
    out_chars = []
    for ch in raw:
        try:
            ch.encode("latin-1")
            out_chars.append(ch)
        except UnicodeEncodeError:
            decomposed = unicodedata.normalize("NFKD", ch)
            ascii_part = "".join(c for c in decomposed if ord(c) < 128)
            out_chars.append(ascii_part or "?")
    joined = "".join(out_chars)
    return joined.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def export_league_pdf(league: League) -> bytes:
    """Generate a clean multi-page PDF 1.4 league report without external dependencies."""
    participants = list(league.participants.select_related("team").order_by("seed_order", "id"))
    fixtures = list(
        league.fixtures.select_related("home_team", "away_team").order_by(
            "round_number", "sort_order", "id"
        )
    )
    standings = calculate_league_standings(
        league, participants=participants, fixtures=fixtures
    )
    stats = calculate_league_statistics(league, standings=standings, fixtures=fixtures)

    # Build logical lines with styling tags: (font, size, text)
    lines = [
        ("F2", 16, f"{league.name} — League Report"),
        (
            "F1",
            10,
            f"Format: {league.format_label} | {league.gender_label} {league.team_type_label} | "
            f"Status: {league.status_label} | Completion: {stats['completion_percentage']}%",
        ),
        (
            "F1",
            10,
            f"Matches: {stats['completed_matches']}/{stats['total_fixtures']} completed | "
            f"Total Goals: {stats['total_goals']} | Avg Goals/Match: {stats['average_goals_display']}",
        ),
        ("F1", 8, ""),
        ("F2", 12, "STANDINGS"),
        ("F2", 9, f"{'Pos':>3}  {'Team':<28} {'P':>3} {'W':>3} {'D':>3} {'L':>3} {'GF':>4} {'GA':>4} {'GD':>4} {'Pts':>4}"),
        ("F1", 9, "-" * 74),
    ]
    for row in standings:
        t_name = row["team"]["name"][:28]
        gd_str = f"{row['gd']:+d}" if row["gd"] != 0 else "0"
        lines.append(
            (
                "F1",
                9,
                f"{row['position']:>3}  {t_name:<28} {row['played']:>3} {row['won']:>3} "
                f"{row['drawn']:>3} {row['lost']:>3} {row['gf']:>4} {row['ga']:>4} {gd_str:>4} {row['points']:>4}",
            )
        )

    lines.append(("F1", 8, ""))
    lines.append(("F2", 12, "FIXTURES & RESULTS"))
    lines.append(("F1", 9, "-" * 74))

    current_round = None
    for fx in fixtures:
        if fx.round_number != current_round:
            current_round = fx.round_number
            lines.append(("F2", 10, f"Round {current_round}"))
        score_text = (
            f"{fx.home_score} - {fx.away_score}"
            if fx.status == Fixture.STATUS_COMPLETED
            else fx.get_status_display()
        )
        date_text = fx.match_date.strftime(" (%Y-%m-%d)") if fx.match_date else ""
        lines.append(
            (
                "F1",
                9,
                f"  {fx.home_team.name[:24]:<24}  {score_text:^11}  {fx.away_team.name[:24]:<24}{date_text}",
            )
        )

    # Paginate into Letter/A4 pages (~760pt height, start y=790, bottom y=50)
    pages_cmds: List[str] = []
    cmds: List[str] = []
    y = 790
    for font_id, size, text in lines:
        step = size + 6
        if y - step < 50:
            pages_cmds.append("\n".join(cmds))
            cmds = []
            y = 790
        if text:
            safe = _pdf_safe_text(text)
            cmds.append(f"BT /{font_id} {size} Tf 42 {y} Td ({safe}) Tj ET")
        y -= step
    if cmds or not pages_cmds:
        pages_cmds.append("\n".join(cmds))

    # Assemble PDF objects
    # 1: Catalog, 2: Pages, 3: Font F1 (Courier), 4: Font F2 (Courier-Bold)
    # Using Courier monospace keeps table columns neatly aligned!
    objects: List[bytes] = []
    page_obj_nums: List[int] = []

    objects.append(b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n")
    # Placeholder for Pages (index 1)
    objects.append(b"")
    objects.append(
        b"3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>\nendobj\n"
    )
    objects.append(
        b"4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Courier-Bold /Encoding /WinAnsiEncoding >>\nendobj\n"
    )

    next_obj_num = 5
    for stream_text in pages_cmds:
        stream_bytes = stream_text.encode("latin-1", errors="replace")
        page_num = next_obj_num
        content_num = next_obj_num + 1
        next_obj_num += 2
        page_obj_nums.append(page_num)

        objects.append(
            (
                f"{page_num} 0 obj\n"
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
                f"/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> "
                f"/Contents {content_num} 0 R >>\nendobj\n"
            ).encode("ascii")
        )
        objects.append(
            (
                f"{content_num} 0 obj\n<< /Length {len(stream_bytes)} >>\nstream\n"
            ).encode("ascii")
            + stream_bytes
            + b"\nendstream\nendobj\n"
        )

    kids_str = " ".join(f"{n} 0 R" for n in page_obj_nums)
    objects[1] = (
        f"2 0 obj\n<< /Type /Pages /Kids [{kids_str}] /Count {len(page_obj_nums)} >>\nendobj\n"
    ).encode("ascii")

    pdf_buf = io.BytesIO()
    pdf_buf.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for obj in objects:
        offsets.append(pdf_buf.tell())
        pdf_buf.write(obj)

    xref_pos = pdf_buf.tell()
    pdf_buf.write(f"xref\n0 {len(objects) + 1}\n".encode("ascii"))
    pdf_buf.write(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf_buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    pdf_buf.write(
        (
            f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n"
            f"startxref\n{xref_pos}\n%%EOF\n"
        ).encode("ascii")
    )
    return pdf_buf.getvalue()
