"""Native-format readers for strict CUA checkers (stdlib only).

Parses ImageJ ROI zip/CSV, ODS/ODT packages (cells, formulas, charts, text,
tables, images), GIMP XCF layers, and decodes 8-bit PNG pixels without Pillow.
"""
from __future__ import annotations

import io
import re
import struct
import zipfile
import zlib
from urllib.parse import unquote
from xml.etree import ElementTree as ET


# --------------------------------------------------------------------------
# Generic ODF helpers
# --------------------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _zip_files(data: bytes):
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        return zf
    except Exception:
        return None


def parse_ods(data: bytes):
    """Return (sheets, chart_infos).

    sheets: dict name -> list of rows; each cell is a dict with keys
            'v' (float | str | None), 'f' (formula str | None), 't' (type).
    chart_infos: list of dicts describing embedded chart objects.
    """
    zf = _zip_files(data)
    if zf is None:
        return {}, []
    sheets = {}
    try:
        root = ET.fromstring(zf.read("content.xml"))
    except Exception:
        return {}, []
    for table in root.iter():
        if _local(table.tag) != "table":
            continue
        name = None
        for k, v in table.attrib.items():
            if _local(k) == "name":
                name = v
                break
        if not name:
            continue
        rows = []
        for row in table:
            if _local(row.tag) != "table-row":
                continue
            rrep = 1
            for k, v in row.attrib.items():
                if _local(k) == "number-rows-repeated":
                    try:
                        rrep = min(int(v), 5000)
                    except Exception:
                        rrep = 1
            cells = []
            for cell in row:
                if _local(cell.tag) not in ("table-cell", "covered-table-cell"):
                    continue
                crep = 1
                for k, v in cell.attrib.items():
                    if _local(k) == "number-columns-repeated":
                        try:
                            crep = min(int(v), 512)
                        except Exception:
                            crep = 1
                f = None
                vtype = None
                val = None
                for k, v in cell.attrib.items():
                    lk = _local(k)
                    if lk == "formula":
                        f = v
                    elif lk == "value-type":
                        vtype = v
                    elif lk == "value":
                        try:
                            val = float(v)
                        except Exception:
                            val = v
                    elif lk == "string-value":
                        val = v
                    elif lk == "boolean-value":
                        val = 1.0 if v in ("true", "1") else 0.0
                    elif lk == "date-value":
                        val = v
                if val is None:
                    parts = []
                    for p in cell:
                        if _local(p.tag) in ("p", "h"):
                            parts.append("".join(p.itertext()))
                    txt = "\n".join(parts).strip()
                    if vtype in ("float", "percentage", "currency"):
                        try:
                            val = float(txt) if txt else None
                        except Exception:
                            val = None
                    elif txt != "":
                        val = txt
                c = {"v": val, "f": f, "t": vtype}
                if crep <= 0:
                    crep = 1
                if crep > 1:
                    cells.extend([dict(c) for _ in range(crep)])
                else:
                    cells.append(c)
            # trim trailing empty cells
            while cells and cells[-1]["v"] in (None, "") and not cells[-1]["f"]:
                cells.pop()
            if rrep <= 0:
                rrep = 1
            for _ in range(rrep):
                rows.append([dict(c) for c in cells])
        # trim trailing empty rows
        def _row_empty(r):
            return all((c["v"] in (None, "")) and not c["f"] for c in r)
        while rows and _row_empty(rows[-1]):
            rows.pop()
        sheets[name] = rows

    charts = []
    for n in zf.namelist():
        if not n.endswith("content.xml") or n == "content.xml":
            continue
        try:
            txt = zf.read(n).decode("utf-8", errors="ignore")
        except Exception:
            continue
        if "<chart:chart" not in txt:
            continue
        try:
            croot = ET.fromstring(txt)
        except Exception:
            charts.append({"path": n, "has_chart": True, "series": 0, "title": "", "class": ""})
            continue
        nseries = 0
        title = ""
        cls = ""
        for el in croot.iter():
            lk = _local(el.tag)
            if lk == "series":
                nseries += 1
            elif lk == "chart":
                for k, v in el.attrib.items():
                    if _local(k) == "class":
                        cls = v
            elif lk == "title":
                t = "".join(el.itertext()).strip()
                if t and not title:
                    title = t
        charts.append({"path": n, "has_chart": True, "series": nseries, "title": title, "class": cls})
    from runners.ods_check import check_caches
    check_caches(sheets)
    return sheets, charts


def sheet_values(sheets, name):
    """Simple value matrix for a sheet (None for missing cells)."""
    rows = sheets.get(name)
    if rows is None:
        return None
    return [[c["v"] for c in r] for r in rows if r]


def sheet_formula_stats(sheets, name):
    rows = sheets.get(name, [])
    total = 0
    with_formula = 0
    for r in rows[1:]:
        for c in r:
            if c["v"] not in (None, ""):
                total += 1
                if c["f"]:
                    with_formula += 1
    return with_formula, total


_ANY_IMAGE = object()


def _same_figure(data, expected):
    dims = png_info(data)
    if not expected or not dims or dims != png_info(expected):
        return False
    if data == expected:
        return data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")
    # Writer may recompress a PNG or strip its ancillary metadata.
    pixels = png_to_rgb(data, keep_alpha=True)
    return pixels is not None and pixels == png_to_rgb(expected, keep_alpha=True)


def parse_odt(data: bytes, *, expected_png=_ANY_IMAGE):
    """List only linked package images; passing None means a missing required export."""
    zf = _zip_files(data)
    if zf is None:
        return {"text": "", "paragraphs": [], "headings": [], "tables": [], "images": [], "names": []}
    names = zf.namelist()
    try:
        root = ET.fromstring(zf.read("content.xml"))
    except Exception:
        return {"text": "", "paragraphs": [], "headings": [], "tables": [], "images": [], "names": names}
    paragraphs, headings, tables = [], [], []
    for el in root.iter():
        lk = _local(el.tag)
        if lk == "p":
            t = "".join(el.itertext()).strip()
            if t:
                paragraphs.append(t)
        elif lk == "h":
            t = "".join(el.itertext()).strip()
            if t:
                headings.append(t)
        elif lk == "table":
            rows = []
            for tr in el.iter():
                if _local(tr.tag) != "table-row":
                    continue
                cells = []
                for tc in tr:
                    if _local(tc.tag) != "table-cell":
                        continue
                    cells.append(" ".join("".join(p.itertext()).strip() for p in tc if _local(p.tag) == "p").strip())
                if any(cells):
                    rows.append(cells)
            if rows:
                tables.append(rows)
    all_text = "\n".join(paragraphs + headings)
    images = []
    ns = {"office": "urn:oasis:names:tc:opendocument:xmlns:office:1.0",
          "draw": "urn:oasis:names:tc:opendocument:xmlns:drawing:1.0"}
    links = root.findall("office:body/office:text//draw:image", ns)
    seen = set()
    for el in links:
        n = unquote(el.get("{http://www.w3.org/1999/xlink}href", "")).removeprefix("./")
        if (not n.startswith("Pictures/") or ".." in n.split("/") or n.endswith("/")
                or n in seen or names.count(n) != 1):
            continue
        seen.add(n)
        try:
            blob = zf.read(n)
        except (RuntimeError, OSError, zipfile.BadZipFile, zlib.error):
            continue
        if expected_png is not _ANY_IMAGE and not _same_figure(blob, expected_png):
            continue
        images.append({"name": n, "size": len(blob), "png": png_info(blob)})
    has_draw_image = bool(links)
    return {"text": all_text, "paragraphs": paragraphs, "headings": headings,
            "tables": tables, "images": images, "has_draw_image": has_draw_image, "names": names}


def contains_number(text: str, target: float, rel_tol: float = 0.04, abs_tol: float = 0.02):
    for tok in re.findall(r"[-+]?\d+(?:\.\d+)?", text or ""):
        try:
            x = float(tok)
        except Exception:
            continue
        if abs(x - target) <= abs_tol or (abs(target) > 1e-9 and abs(x - target) / abs(target) <= rel_tol):
            return True
    return False


# --------------------------------------------------------------------------
# ImageJ CSV / ROI zip
# --------------------------------------------------------------------------
def parse_imagej_csv(text: str):
    """Parse an ImageJ Results CSV into dicts with normalized keys."""
    import csv
    cleaned = (text or "").replace("\ufeff", "")
    lines = [ln for ln in cleaned.splitlines() if ln.strip()]
    if not lines:
        return [], []
    reader = csv.reader(lines)
    raw_rows = [r for r in reader if any(str(x).strip() for x in r)]
    if not raw_rows:
        return [], []
    header = [str(h).strip() for h in raw_rows[0]]
    # ImageJ often writes a leading unnamed index column
    idx = {}
    for i, h in enumerate(header):
        hl = h.lower()
        if hl == "area":
            idx["Area"] = i
        elif hl in ("mean", "mean gray value"):
            idx["Mean"] = i
        elif hl.startswith("circ"):
            idx["Circ"] = i
        elif hl == "label":
            idx["Label"] = i
    rows = []
    for r in raw_rows[1:]:
        if len(r) < max(idx.values(), default=0) + 1:
            continue
        d = {}
        try:
            d["Area"] = float(str(r[idx["Area"]]).replace(",", "")) if "Area" in idx else None
            d["Mean"] = float(str(r[idx["Mean"]]).replace(",", "")) if "Mean" in idx else None
            d["Circ"] = float(str(r[idx["Circ"]]).replace(",", "")) if "Circ" in idx else None
        except Exception:
            continue
        if d["Area"] is None or d["Mean"] is None:
            continue
        d["Label"] = r[idx["Label"]].strip() if "Label" in idx else ""
        rows.append(d)
    return header, rows


def parse_roi_zip(data: bytes):
    """Parse ImageJ .zip ROI set -> list of ROI dicts (area_px via shoelace)."""
    out = []
    zf = _zip_files(data)
    if zf is None:
        return out
    for name in zf.namelist():
        if not name.lower().endswith(".roi"):
            continue
        try:
            b = zf.read(name)
            if len(b) < 64 or b[:4] != b"Iout":
                out.append({"name": name, "valid": False})
                continue
            top, left, bottom, right = struct.unpack(">hhhh", b[8:16])
            n = struct.unpack(">h", b[16:18])[0]
            roi_type = b[6]
            valid = bottom >= top and right >= left
            area_px = 0.0
            if valid and roi_type == 1:
                # rectangle ROI: nCoordinates may be 0; right/bottom are exclusive bounds
                area_px = float(max(0, right - left) * max(0, bottom - top))
            elif valid and roi_type == 2:
                # oval ROI: nCoordinates may be 0, approximate by ellipse area
                area_px = float(3.141592653589793 / 4.0 * max(0, right - left) * max(0, bottom - top))
            elif valid:
                valid = 0 < n < 20000
                if valid:
                    pos = 64
                    if pos + 4 * n <= len(b):
                        xs = struct.unpack(">" + "h" * n, b[pos:pos + 2 * n])
                        ys = struct.unpack(">" + "h" * n, b[pos + 2 * n:pos + 4 * n])
                        s = 0
                        for i in range(n):
                            s += xs[i] * ys[(i + 1) % n] - xs[(i + 1) % n] * ys[i]
                        area_px = abs(s) / 2.0
                    else:
                        valid = False
            out.append({"name": name, "valid": valid, "width": right - left + 1,
                        "height": bottom - top + 1, "left": left, "top": top,
                        "n": n, "area_px": area_px})
        except Exception:
            out.append({"name": name, "valid": False})
    return out


# --------------------------------------------------------------------------
# GIMP XCF
# --------------------------------------------------------------------------
def _u32(b, p):
    return struct.unpack(">I", b[p:p + 4])[0]


def _i32(b, p):
    return struct.unpack(">i", b[p:p + 4])[0]


def parse_xcf(data: bytes):
    res = {"valid": False, "version": "", "width": 0, "height": 0, "layers": []}
    if not data or not data.startswith(b"gimp xcf"):
        return res
    try:
        nul = data.find(b"\x00")
        if nul < 0:
            return res
        version = data[:nul].decode("ascii", errors="ignore")
        res["version"] = version
        p = nul + 1
        w, h = struct.unpack(">II", data[p:p + 8])
        p += 8
        res["width"], res["height"] = w, h
        if version >= "gimp xcf v011":
            p += 4  # base type
            p += 4  # precision
        else:
            p += 4  # base type
        # image properties
        for _ in range(200):
            if p + 8 > len(data):
                break
            pid, psz = struct.unpack(">II", data[p:p + 8])
            p += 8
            if pid == 0:
                break
            p += psz
        # layer offsets
        offsets = []
        if version >= "gimp xcf v011":
            while p + 8 <= len(data):
                off = struct.unpack(">Q", data[p:p + 8])[0]
                p += 8
                if off == 0:
                    break
                offsets.append(off)
        else:
            while p + 4 <= len(data):
                off = _u32(data, p)
                p += 4
                if off == 0:
                    break
                offsets.append(off)
        layers = []
        for off in offsets:
            try:
                q = off
                lw, lh, ltype = struct.unpack(">III", data[q:q + 12])
                q += 12
                nlen = _u32(data, q)
                q += 4
                raw_name = data[q:q + max(0, nlen - 1)] if nlen > 0 else b""
                name = raw_name.decode("utf-8", errors="replace")
                q += nlen
                l = {"name": name, "width": lw, "height": lh, "type": ltype,
                     "visible": 1, "opacity": 255, "x": 0, "y": 0, "text": None}
                for _ in range(200):
                    if q + 8 > len(data):
                        break
                    pid, psz = struct.unpack(">II", data[q:q + 8])
                    q += 8
                    if pid == 0:
                        break
                    val = data[q:q + psz]
                    if pid == 15 and psz >= 8:
                        l["x"], l["y"] = struct.unpack(">ii", val[:8])
                    elif pid == 6 and psz >= 4:
                        l["opacity"] = struct.unpack(">i", val[:4])[0]
                    elif pid == 8 and psz >= 4:
                        l["visible"] = struct.unpack(">i", val[:4])[0]
                    elif pid == 21 and psz >= 24:
                        try:
                            z = 0
                            pnlen = struct.unpack(">I", val[z:z + 4])[0]
                            z += 4
                            pname = val[z:z + max(0, pnlen - 1)].decode("utf-8", errors="replace")
                            z += pnlen
                            z += 4  # flags
                            plen = struct.unpack(">I", val[z:z + 4])[0]
                            z += 4
                            pdata = val[z:z + plen]
                            if pname == "gimp-text-layer":
                                s = pdata.decode("utf-8", errors="ignore")
                                m = re.search(r'\(text\s+"((?:[^"\\]|\\.)*)"\)', s)
                                if m:
                                    l["text"] = m.group(1).replace('\\"', '"')
                                elif "(text" in s:
                                    l["text"] = s[:200]
                        except Exception:
                            pass
                    q += psz
                layers.append(l)
            except Exception:
                continue
        res["layers"] = layers
        res["valid"] = len(layers) > 0
    except Exception:
        return res
    return res


# --------------------------------------------------------------------------
# PNG decode
# --------------------------------------------------------------------------
def png_info(data: bytes):
    if not data or len(data) < 24 or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    if data[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", data[16:24])
    return (w, h)


def _paeth(a, b, c):
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def png_to_rgb(data: bytes, *, keep_alpha=False):
    """Decode 8-bit non-interlaced PNG to (w, h, RGB), optionally with an alpha plane."""
    if not data or not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return None
    pos = 8
    w = h = bit_depth = color_type = interlace = None
    idat = bytearray()
    palette = None
    transparency = None
    while pos + 8 <= len(data):
        ln, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + ln]
        pos += 12 + ln
        if pos > len(data):
            return None
        if ctype == b"IHDR":
            if ln != 13:
                return None
            w, h, bit_depth, color_type, _c, _f, interlace = struct.unpack(">IIBBBBB", chunk[:13])
        elif ctype == b"PLTE":
            palette = chunk
        elif ctype == b"tRNS":
            transparency = chunk
        elif ctype == b"IDAT":
            idat.extend(chunk)
        elif ctype == b"IEND":
            break
    else:
        return None
    if not w or not h or bit_depth != 8 or interlace not in (0, None):
        return None
    if color_type == 3 and not palette:
        return None
    if color_type not in (0, 2, 3, 4, 6):
        return None
    try:
        raw = zlib.decompress(bytes(idat))
    except Exception:
        return None
    bpp = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[color_type]
    stride = w * bpp
    if len(raw) < h * (stride + 1):
        return None
    prev = bytearray(stride)
    out = bytearray(w * h * 3)
    alpha = bytearray() if keep_alpha else None
    oi = 0
    ri = 0
    for y in range(h):
        ft = raw[ri]
        ri += 1
        row = bytearray(raw[ri:ri + stride])
        ri += stride
        if ft == 1:
            for i in range(bpp, stride):
                row[i] = (row[i] + row[i - bpp]) & 255
        elif ft == 2:
            for i in range(stride):
                row[i] = (row[i] + prev[i]) & 255
        elif ft == 3:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + ((a + prev[i]) >> 1)) & 255
        elif ft == 4:
            for i in range(stride):
                a = row[i - bpp] if i >= bpp else 0
                c = prev[i - bpp] if i >= bpp else 0
                row[i] = (row[i] + _paeth(a, prev[i], c)) & 255
        elif ft != 0:
            return None
        prev = row
        if keep_alpha:
            if color_type in (4, 6):
                alpha.extend(row[bpp - 1::bpp])
            elif transparency is not None and color_type == 3:
                alpha.extend(transparency[i] if i < len(transparency) else 255 for i in row)
            elif transparency is not None:
                key = transparency[1::2]
                alpha.extend(0 if row[i:i+bpp] == key else 255 for i in range(0, stride, bpp))
            else:
                alpha.extend(b"\xff" * w)
        if color_type == 6:
            for x in range(w):
                r, g, b = row[4 * x], row[4 * x + 1], row[4 * x + 2]
                out[oi] = r; out[oi + 1] = g; out[oi + 2] = b
                oi += 3
        elif color_type == 2:
            out[oi:oi + w * 3] = row
            oi += w * 3
        elif color_type == 0:
            for x in range(w):
                v = row[x]
                out[oi] = v; out[oi + 1] = v; out[oi + 2] = v
                oi += 3
        elif color_type == 4:
            for x in range(w):
                v = row[2 * x]
                out[oi] = v; out[oi + 1] = v; out[oi + 2] = v
                oi += 3
        elif color_type == 3 and palette is not None:
            for x in range(w):
                idx = row[x] * 3
                if idx + 2 >= len(palette):
                    return None
                out[oi] = palette[idx]; out[oi + 1] = palette[idx + 1]; out[oi + 2] = palette[idx + 2]
                oi += 3
    if keep_alpha:
        return w, h, out, alpha
    return w, h, out


def rgb_region_stats(w, h, rgb: bytearray, x0, y0, x1, y1):
    x0 = max(0, x0); y0 = max(0, y0); x1 = min(w, x1); y1 = min(h, y1)
    if x1 <= x0 or y1 <= y0:
        return None
    n = 0
    sr = sg = sb = 0
    blue_dom = green_dom = red_dom = bright = white = 0
    for y in range(y0, y1):
        base = y * w * 3
        for x in range(x0, x1):
            i = base + x * 3
            r, g, b = rgb[i], rgb[i + 1], rgb[i + 2]
            n += 1
            sr += r; sg += g; sb += b
            if b > 25 and b > r + 15 and b > g + 5:
                blue_dom += 1
            if g > 25 and g > r + 15 and g >= b - 5:
                green_dom += 1
            if r > 25 and r > g + 15 and r > b + 15:
                red_dom += 1
            if r + g + b > 90:
                bright += 1
            if r > 225 and g > 225 and b > 225:
                white += 1
    if n == 0:
        return None
    return {"mean_r": sr / n, "mean_g": sg / n, "mean_b": sb / n,
            "blue_frac": blue_dom / n, "green_frac": green_dom / n,
            "red_frac": red_dom / n, "bright_frac": bright / n, "white_frac": white / n,
            "n": n}
