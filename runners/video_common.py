"""Shared helpers for video-derived benchmark tasks (stdlib-only checkers + builders)."""
from __future__ import annotations
import io, json, struct, zipfile

def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

def build_ods(sheets, chart_sheet=None, chart_title="Chart"):
    """Build a minimal ODS with sheets mapping name -> matrix.

    A cell may be a scalar or {'v': value, 'f': '=FORMULA'}.
    """
    tables = []
    for name, rows in sheets.items():
        trs = []
        for row in rows:
            cells = []
            for c in row:
                f = None
                v = c
                if isinstance(c, dict):
                    v = c.get("v")
                    f = c.get("f")
                if isinstance(v, bool):
                    v = 1 if v else 0
                if isinstance(v, (int, float)):
                    fa = f' table:formula="{esc("of:" + f if f and not f.startswith("of:") else f)}"' if f else ""
                    cells.append(f'<table:table-cell{fa} office:value-type="float" office:value="{v}"><text:p>{v}</text:p></table:table-cell>')
                elif v is None:
                    cells.append("<table:table-cell/>")
                else:
                    cells.append(f'<table:table-cell office:value-type="string"><text:p>{esc(v)}</text:p></table:table-cell>')
            trs.append("<table:table-row>" + "".join(cells) + "</table:table-row>")
        tables.append(f'<table:table table:name="{esc(name)}">' + "".join(trs) + "</table:table>")
    ns = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
          'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
          'xmlns:of="urn:oasis:names:tc:opendocument:xmlns:of:1.2" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0"')
    content = f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {ns}><office:body><office:spreadsheet>{"".join(tables)}</office:spreadsheet></office:body></office:document-content>'
    manifest_entries = ['<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.spreadsheet"/>',
                        '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>']
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.spreadsheet", compress_type=zipfile.ZIP_STORED)
        zf.writestr("content.xml", content)
        if chart_sheet:
            chart_xml = ('<?xml version="1.0" encoding="UTF-8"?>'
                         '<office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                         'xmlns:chart="urn:oasis:names:tc:opendocument:xmlns:chart:1.0" '
                         'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
                         'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0">'
                         '<office:body><office:chart><chart:chart chart:class="chart:bar">'
                         f'<chart:title><text:p>{esc(chart_title)}</text:p></chart:title>'
                         '<chart:plot-area><chart:series chart:values-cell-range-address="Summary.B2:B2"/></chart:plot-area>'
                         '</chart:chart></office:chart></office:body></office:document-content>')
            zf.writestr("Object 1/content.xml", chart_xml)
            manifest_entries.append('<manifest:file-entry manifest:full-path="Object 1/" manifest:media-type="application/vnd.oasis.opendocument.chart"/>')
            manifest_entries.append('<manifest:file-entry manifest:full-path="Object 1/content.xml" manifest:media-type="text/xml"/>')
        manifest = '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">' + "".join(manifest_entries) + '</manifest:manifest>'
        zf.writestr("META-INF/manifest.xml", manifest)
    return buf.getvalue()

def build_odt(title, sections, table=None, image_png=None, figure_caption=None):
    """sections: list of (heading, [paragraphs]) or list of headings.
    table: list of rows (first row header)."""
    ns = ('xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
          'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" '
          'xmlns:table="urn:oasis:names:tc:opendocument:xmlns:table:1.0" '
          'xmlns:draw="urn:oasis:names:tc:opendocument:xmlns:drawing:1.0" '
          'xmlns:xlink="http://www.w3.org/1999/xlink"')
    parts = [f'<text:h text:outline-level="1">{esc(title)}</text:h>']
    for heading, paras in sections:
        parts.append(f'<text:h text:outline-level="2">{esc(heading)}</text:h>')
        for p in paras:
            parts.append(f'<text:p>{esc(p)}</text:p>')
    if table:
        trs = []
        for row in table:
            cells = "".join(f'<table:table-cell><text:p>{esc(c)}</text:p></table:table-cell>' for c in row)
            trs.append(f'<table:table-row>{cells}</table:table-row>')
        parts.append('<table:table>' + "".join(trs) + '</table:table>')
    if image_png is not None:
        parts.append('<text:p><draw:frame draw:name="Figure1" text:anchor-type="as-char" svg:width="12cm" svg:height="8cm"><draw:image xlink:href="Pictures/figure.png" xlink:type="simple" xlink:show="embed" xlink:actuate="onLoad"/></draw:frame></text:p>')
        if figure_caption:
            parts.append(f'<text:p>{esc(figure_caption)}</text:p>')
    content = f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {ns} xmlns:svg="urn:oasis:names:tc:opendocument:xmlns:svg-compatible:1.0"><office:body><office:text>{"".join(parts)}</office:text></office:body></office:document-content>'
    me = ['<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>',
          '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/>']
    if image_png is not None:
        me.append('<manifest:file-entry manifest:full-path="Pictures/figure.png" manifest:media-type="image/png"/>')
    manifest = '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0" manifest:version="1.3">' + "".join(me) + '</manifest:manifest>'
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("mimetype", "application/vnd.oasis.opendocument.text", compress_type=zipfile.ZIP_STORED)
        zf.writestr("content.xml", content)
        if image_png is not None:
            zf.writestr("Pictures/figure.png", image_png)
        zf.writestr("META-INF/manifest.xml", manifest)
    return buf.getvalue()

def close(a, b, rel=0.05, abs_tol=0.02):
    try:
        a = float(a); b = float(b)
    except Exception:
        return False
    return abs(a - b) <= max(abs_tol, rel * abs(b))

def as_float(v):
    try:
        return float(v)
    except Exception:
        return None
