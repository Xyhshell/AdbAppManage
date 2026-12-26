from __future__ import annotations

import struct
import zipfile
import zlib

_RES_STRING_POOL_TYPE = 0x0001
_RES_TABLE_TYPE = 0x0002
_RES_XML_TYPE = 0x0003
_RES_XML_START_ELEMENT_TYPE = 0x0102
_RES_XML_RESOURCE_MAP_TYPE = 0x0180
_RES_TABLE_PACKAGE_TYPE = 0x0200
_RES_TABLE_TYPE_TYPE = 0x0201

_ATTR_LABEL = 0x01010001
_ATTR_ICON = 0x01010002
_ATTR_ROUND_ICON = 0x0101052C

class ArscTable:
    def __init__(self, data: bytes):
        self.data = data or b""
        self.valid = False
        self._gstrings = None
        self._pkgs: dict = {}
        if len(self.data) >= 12:
            typ, hsz, total = struct.unpack_from("<HHI", self.data, 0)
            if typ == _RES_TABLE_TYPE:
                self.valid = True
                end = min(len(self.data), total or len(self.data))
                pos = hsz
                while pos + 8 <= end:
                    try:
                        ctyp, _chsz, csz = struct.unpack_from("<HHI", self.data, pos)
                    except struct.error:
                        break
                    if csz < 8:
                        break
                    if ctyp == _RES_TABLE_PACKAGE_TYPE:
                        try:
                            pid = struct.unpack_from("<I", self.data, pos + 8)[0]
                        except struct.error:
                            pid = -1
                        if pid not in self._pkgs:
                            self._pkgs[pid] = (pos, csz)
                    pos += csz

    def strings(self) -> list:
        if self._gstrings is None:
            self._gstrings = []
            if self.valid:
                _t, hsz, total = struct.unpack_from("<HHI", self.data, 0)
                end = min(len(self.data), total or len(self.data))
                pos = hsz
                while pos + 8 <= end:
                    try:
                        ctyp, _chsz, csz = struct.unpack_from("<HHI", self.data, pos)
                    except struct.error:
                        break
                    if csz < 8:
                        break
                    if ctyp == _RES_STRING_POOL_TYPE:
                        self._gstrings = _parse_string_pool(self.data, pos)
                        break
                    pos += csz
        return self._gstrings

    def configs(self, res_id: int) -> list:
        pkg_id = (res_id >> 24) & 0xFF
        type_id = (res_id >> 16) & 0xFF
        entry_idx = res_id & 0xFFFF
        pk = self._pkgs.get(pkg_id)
        if not pk:
            return []
        data = self.data
        pkg_start, pkg_size = pk
        try:
            _t, phsz, _s = struct.unpack_from("<HHI", data, pkg_start)
        except struct.error:
            return []
        pos = pkg_start + phsz
        end = min(len(data), pkg_start + pkg_size)
        out = []
        while pos + 8 <= end:
            try:
                ctyp, chsz, csz = struct.unpack_from("<HHI", data, pos)
            except struct.error:
                break
            if csz < 8:
                break
            if ctyp == _RES_TABLE_TYPE_TYPE and pos + 20 <= len(data) and data[pos + 8] == type_id:
                flags = data[pos + 9]
                try:
                    entry_count, entries_start = struct.unpack_from("<II", data, pos + 12)
                    clang, cregion = _config_locale(data, pos + 20)
                    density = struct.unpack_from("<H", data, pos + 34)[0]
                except struct.error:
                    pos += csz
                    continue
                off_base = pos + chsz
                eoff = None
                try:
                    if flags & 0x01:
                        for k in range(entry_count):
                            idx, off4 = struct.unpack_from("<HH", data, off_base + k * 4)
                            if idx == entry_idx:
                                eoff = off4 * 4
                                break
                    elif flags & 0x02:
                        if entry_idx < entry_count:
                            o16 = struct.unpack_from("<H", data, off_base + entry_idx * 2)[0]
                            if o16 != 0xFFFF:
                                eoff = o16 * 4
                    elif entry_idx < entry_count:
                        o32 = struct.unpack_from("<I", data, off_base + entry_idx * 4)[0]
                        if o32 != 0xFFFFFFFF:
                            eoff = o32
                except struct.error:
                    eoff = None
                if eoff is not None:
                    eval_off = pos + entries_start + eoff
                    try:
                        e_size, e_flags, e_key = struct.unpack_from("<HHI", data, eval_off)
                        v_type, v_data = -1, -1
                        if e_flags & 0x0008:
                            v_type = (e_flags >> 8) & 0xFF
                            v_data = e_key
                        elif not (e_flags & 0x0001):
                            v_off = eval_off + e_size
                            _vs, _vr, v_type, v_data = struct.unpack_from("<HBBI", data, v_off)
                        if v_type >= 0:
                            out.append({
                                "lang": clang, "region": cregion, "density": int(density),
                                "v_type": v_type, "v_data": v_data,
                            })
                    except struct.error:
                        pass
            pos += csz
        return out


def parse_manifest_info(axml: bytes, arsc: bytes = None, lang: str = "zh", region: str = "CN") -> dict:
    info = {"label": "", "icon": 0, "round_icon": 0}
    if not axml or len(axml) < 8:
        return info
    typ, hsz, total = struct.unpack_from("<HHI", axml, 0)
    if typ != _RES_XML_TYPE:
        return info
    n = min(len(axml), total or len(axml))
    strings = []
    res_ids = []
    pos = hsz
    while pos + 8 <= n:
        try:
            ctyp, chsz, csz = struct.unpack_from("<HHI", axml, pos)
        except struct.error:
            break
        if csz < 8:
            break
        if ctyp == _RES_STRING_POOL_TYPE and not strings:
            strings = _parse_string_pool(axml, pos)
        elif ctyp == _RES_XML_RESOURCE_MAP_TYPE:
            cnt = max(0, (csz - chsz) // 4)
            res_ids = list(struct.unpack_from("<%dI" % cnt, axml, pos + chsz))
        elif ctyp == _RES_XML_START_ELEMENT_TYPE:
            ext = pos + chsz
            try:
                _ns_idx, name_idx = struct.unpack_from("<ii", axml, ext)
                attr_start, attr_size, attr_count = struct.unpack_from("<HHH", axml, ext + 8)
            except struct.error:
                break
            elem_name = strings[name_idx] if 0 <= name_idx < len(strings) else ""
            if elem_name == "application":
                literal = ""
                raw = ""
                ref = 0
                abase = ext + attr_start
                for k in range(attr_count):
                    ao = abase + k * attr_size
                    try:
                        _a_ns, a_name, a_raw = struct.unpack_from("<iii", axml, ao)
                        _vs, _vr, v_type, v_data = struct.unpack_from("<HBBI", axml, ao + 12)
                    except struct.error:
                        break
                    rid = res_ids[a_name] if 0 <= a_name < len(res_ids) else 0
                    aname = strings[a_name] if 0 <= a_name < len(strings) else ""
                    if rid == _ATTR_LABEL or (rid == 0 and aname == "label"):
                        if v_type == 0x03 and 0 <= v_data < len(strings):
                            literal = strings[v_data]
                        elif v_type == 0x01 and v_data:
                            ref = v_data
                        if not literal and not ref and 0 <= a_raw < len(strings):
                            raw = strings[a_raw]
                    elif rid == _ATTR_ICON or (rid == 0 and aname == "icon"):
                        if v_type == 0x01 and v_data:
                            info["icon"] = v_data
                        elif v_type == 0x03 and 0 <= v_data < len(strings):
                            info["icon_path"] = strings[v_data]
                    elif rid == _ATTR_ROUND_ICON or (rid == 0 and aname == "roundIcon"):
                        if v_type == 0x01 and v_data:
                            info["round_icon"] = v_data
                label = literal.strip()
                if not label and ref and arsc:
                    label = resolve_string_resource(arsc, ref, lang, region).strip()
                if not label and raw.strip():
                    label = raw.strip()
                info["label"] = label
                return info
        pos += csz
    return info


def parse_manifest_label(axml: bytes, arsc: bytes = None, lang: str = "zh", region: str = "CN") -> str:
    try:
        return parse_manifest_info(axml, arsc, lang, region).get("label", "")
    except Exception:  # noqa: BLE001
        return ""


def parse_axml_elements(axml: bytes) -> list:
    out = []
    if not axml or len(axml) < 8:
        return out
    typ, hsz, total = struct.unpack_from("<HHI", axml, 0)
    if typ != _RES_XML_TYPE:
        return out
    n = min(len(axml), total or len(axml))
    strings = []
    res_ids = []
    pos = hsz
    while pos + 8 <= n:
        try:
            ctyp, chsz, csz = struct.unpack_from("<HHI", axml, pos)
        except struct.error:
            break
        if csz < 8:
            break
        if ctyp == _RES_STRING_POOL_TYPE and not strings:
            strings = _parse_string_pool(axml, pos)
        elif ctyp == _RES_XML_RESOURCE_MAP_TYPE:
            cnt = max(0, (csz - chsz) // 4)
            res_ids = list(struct.unpack_from("<%dI" % cnt, axml, pos + chsz))
        elif ctyp == _RES_XML_START_ELEMENT_TYPE:
            ext = pos + chsz
            try:
                _ns_idx, name_idx = struct.unpack_from("<ii", axml, ext)
                attr_start, attr_size, attr_count = struct.unpack_from("<HHH", axml, ext + 8)
            except struct.error:
                break
            attrs = []
            abase = ext + attr_start
            for k in range(attr_count):
                ao = abase + k * attr_size
                if ao + 20 > n:
                    break
                try:
                    a_ns, a_name, _a_raw, _vs, _vr, v_type, v_data = struct.unpack_from("<iiiHBBI", axml, ao)
                except struct.error:
                    break
                attrs.append({
                    "name": strings[a_name] if 0 <= a_name < len(strings) else "",
                    "res_id": res_ids[a_name] if 0 <= a_name < len(res_ids) else 0,
                    "v_type": v_type,
                    "v_data": v_data,
                })
            out.append({
                "name": strings[name_idx] if 0 <= name_idx < len(strings) else "",
                "attrs": attrs,
            })
        pos += csz
    return out


def _density_rank(d: int) -> int:
    if d in (0, 0xFFFF):
        return -10
    if d == 0xFFFE:
        return -5
    return int(d)


def _collect_targets(table: ArscTable, res_id: int, depth: int = 0, seen: set = None, out: list = None) -> list:
    if out is None:
        out = []
    if not res_id or depth > 6:
        return out
    if seen is None:
        seen = set()
    if res_id in seen:
        return out
    seen.add(res_id)
    strings = table.strings()
    for c in table.configs(res_id):
        vt, vd = c["v_type"], c["v_data"]
        if vt in (0x1C, 0x1D, 0x1E, 0x1F):
            argb = vd & 0xFFFFFFFF
            if vt in (0x1D, 0x1F) and (argb >> 24) == 0:
                argb |= 0xFF000000
            out.append({"kind": "color", "value": argb, "density": c["density"]})
        elif vt == 0x03:
            s = strings[vd].strip() if 0 <= vd < len(strings) else ""
            if not s:
                continue
            low = s.lower()
            if low.endswith((".png", ".webp", ".jpg", ".jpeg")):
                out.append({"kind": "raster", "path": s, "density": c["density"]})
            elif low.endswith(".xml"):
                out.append({"kind": "xml", "path": s, "density": c["density"]})
            elif s.startswith("res/") or "/" in s:
                out.append({"kind": "file", "path": s, "density": c["density"]})
        elif vt == 0x01 and vd:
            _collect_targets(table, vd, depth + 1, seen, out)
    return out


def _sorted_targets(targets: list) -> list:
    rasters = sorted((t for t in targets if t["kind"] == "raster"),
                     key=lambda t: -_density_rank(t["density"]))
    xmls = sorted((t for t in targets if t["kind"] == "xml"),
                  key=lambda t: (-_density_rank(t["density"]),))
    colors = [t for t in targets if t["kind"] == "color"]
    files = [t for t in targets if t["kind"] == "file"]
    return rasters + files + xmls + colors


def _dedupe_paths(items: list) -> list:
    out = []
    for p in items:
        if p and p not in out:
            out.append(p)
    return out


def plan_icon(arsc, res_id: int) -> dict:
    if not res_id:
        return {"mode": "none"}
    table = arsc if isinstance(arsc, ArscTable) else ArscTable(arsc)
    if not table.valid:
        return {"mode": "none"}
    targets = _sorted_targets(_collect_targets(table, res_id))
    raster_paths = _dedupe_paths([t["path"] for t in targets if t["kind"] == "raster"])
    if raster_paths:
        return {"mode": "raster", "paths": raster_paths}
    xml_paths = _dedupe_paths([t["path"] for t in targets if t["kind"] == "xml"])
    if xml_paths:
        return {"mode": "xml", "paths": xml_paths}
    colors = [t["value"] for t in targets if t["kind"] == "color"]
    if colors:
        return {"mode": "color", "colors": colors}
    return {"mode": "none"}


def _layer_from_targets(table: ArscTable, targets: list) -> dict:
    targets = _sorted_targets(targets)
    rasters = _dedupe_paths([t["path"] for t in targets if t["kind"] == "raster"])
    colors = [t["value"] for t in targets if t["kind"] == "color"]
    return {"paths": rasters, "colors": colors}


def parse_icon_xml(axml: bytes, arsc) -> dict:
    elems = parse_axml_elements(axml)
    if not elems:
        return {"mode": "none"}
    table = arsc if isinstance(arsc, ArscTable) else ArscTable(arsc)
    root = elems[0]["name"]

    if root == "adaptive-icon":
        sections = {"bg": [], "fg": []}
        current = None
        for el in elems[1:]:
            if el["name"] == "background":
                current = "bg"
            elif el["name"] == "foreground":
                current = "fg"
            elif el["name"] == "monochrome":
                current = None
            if current is None:
                continue
            for a in el["attrs"]:
                if a["name"] in ("drawable", "src") and a["v_type"] == 0x01 and a["v_data"]:
                    sections[current].extend(_collect_targets(table, a["v_data"]))
                elif a["name"] in ("color", "drawable") and a["v_type"] in (0x1C, 0x1D, 0x1E, 0x1F):
                    argb = a["v_data"] & 0xFFFFFFFF
                    if a["v_type"] in (0x1D, 0x1F) and (argb >> 24) == 0:
                        argb |= 0xFF000000
                    sections[current].append({"kind": "color", "value": argb, "density": 0})
        bg = _layer_from_targets(table, sections["bg"])
        fg = _layer_from_targets(table, sections["fg"])
        if not fg["paths"] and not fg["colors"]:
            return {"mode": "none"}
        return {"mode": "adaptive", "bg": bg, "fg": fg}

    if root in ("vector",):
        return {"mode": "none"}
    targets = []
    for el in elems:
        for a in el["attrs"]:
            if a["name"] in ("drawable", "src") and a["v_type"] == 0x01 and a["v_data"]:
                targets.extend(_collect_targets(table, a["v_data"]))
                if any(t["kind"] == "raster" for t in targets):
                    break
        if any(t["kind"] == "raster" for t in targets):
            break
    layer = _layer_from_targets(table, targets)
    if layer["paths"]:
        return {"mode": "raster", "paths": layer["paths"]}
    if layer["colors"]:
        return {"mode": "color", "colors": layer["colors"]}
    return {"mode": "none"}


def _parse_string_pool(data: bytes, start: int) -> list:
    typ, hsz, _sz = struct.unpack_from("<HHI", data, start)
    if typ != _RES_STRING_POOL_TYPE or hsz < 28:
        return []
    count, _style_count, flags, strings_start, _styles_start = struct.unpack_from("<IIIII", data, start + 8)
    if count <= 0 or count > 1_000_000:
        return []
    offs = struct.unpack_from("<%dI" % count, data, start + hsz)
    base = start + strings_start
    utf8 = bool(flags & (1 << 8))
    out = []
    n = len(data)
    for off in offs:
        p = base + off
        if p < 0 or p >= n:
            out.append("")
            continue
        if utf8:
            p += 1
            if data[p - 1] & 0x80:
                p += 1
            if p >= n:
                out.append("")
                continue
            m = data[p]
            p += 1
            if m & 0x80:
                m = ((m & 0x7F) << 8) | data[p]
                p += 1
            out.append(data[p:p + m].decode("utf-8", "replace"))
        else:
            if p + 2 > n:
                out.append("")
                continue
            ln = struct.unpack_from("<H", data, p)[0]
            p += 2
            if ln & 0x8000:
                ln = ((ln & 0x7FFF) << 16) | struct.unpack_from("<H", data, p)[0]
                p += 2
            out.append(data[p:p + ln * 2].decode("utf-16-le", "replace"))
    return out


def _config_locale(data: bytes, off: int) -> tuple:
    try:
        size = struct.unpack_from("<I", data, off)[0]
        if size < 12:
            return "", ""
        lang = data[off + 8:off + 10]
        country = data[off + 10:off + 12]
    except struct.error:
        return "", ""
    if lang and lang[0] & 0x80:
        return "", ""
    return lang.decode("ascii", "ignore").lower(), country.decode("ascii", "ignore").upper()


def _resolve_in_package(arsc: bytes, pkg_start: int, pkg_size: int, type_id: int, entry_idx: int,
                        gstrings: list, lang: str, region: str) -> str:
    _t, phsz, _s = struct.unpack_from("<HHI", arsc, pkg_start)
    pos = pkg_start + phsz
    end = min(len(arsc), pkg_start + pkg_size)
    cands = []
    while pos + 8 <= end:
        ctyp, chsz, csz = struct.unpack_from("<HHI", arsc, pos)
        if csz < 8:
            break
        if ctyp == _RES_TABLE_TYPE_TYPE and arsc[pos + 8] == type_id:
            flags = arsc[pos + 9]
            entry_count, entries_start = struct.unpack_from("<II", arsc, pos + 12)
            clang, cregion = _config_locale(arsc, pos + 20)
            off_base = pos + chsz
            eoff = None
            try:
                if flags & 0x01:
                    for k in range(entry_count):
                        idx, off4 = struct.unpack_from("<HH", arsc, off_base + k * 4)
                        if idx == entry_idx:
                            eoff = off4 * 4
                            break
                elif flags & 0x02:
                    if entry_idx < entry_count:
                        o16 = struct.unpack_from("<H", arsc, off_base + entry_idx * 2)[0]
                        if o16 != 0xFFFF:
                            eoff = o16 * 4
                else:
                    if entry_idx < entry_count:
                        o32 = struct.unpack_from("<I", arsc, off_base + entry_idx * 4)[0]
                        if o32 != 0xFFFFFFFF:
                            eoff = o32
            except struct.error:
                eoff = None
            if eoff is not None:
                eval_off = pos + entries_start + eoff
                try:
                    e_size, e_flags, e_key = struct.unpack_from("<HHI", arsc, eval_off)
                    v_type, v_data = -1, -1
                    if e_flags & 0x0008:
                        v_type = (e_flags >> 8) & 0xFF
                        v_data = e_key
                    elif not (e_flags & 0x0001):
                        v_off = eval_off + e_size
                        _vs, _vr, v_type, v_data = struct.unpack_from("<HBBI", arsc, v_off)
                    if v_type == 0x03 and 0 <= v_data < len(gstrings):
                        val = gstrings[v_data].strip()
                        if val:
                            if clang == lang and cregion == region:
                                prio = 3
                            elif clang == lang:
                                prio = 2
                            elif not clang and not cregion:
                                prio = 1
                            else:
                                prio = 0
                            cands.append((prio, val))
                except struct.error:
                    pass
        pos += csz
    if not cands:
        return ""
    cands.sort(key=lambda t: -t[0])
    return cands[0][1]


def resolve_string_resource(arsc: bytes, res_id: int, lang: str = "zh", region: str = "CN") -> str:
    if not arsc or len(arsc) < 12:
        return ""
    typ, hsz, total = struct.unpack_from("<HHI", arsc, 0)
    if typ != _RES_TABLE_TYPE:
        return ""
    pkg_id = (res_id >> 24) & 0xFF
    type_id = (res_id >> 16) & 0xFF
    entry_idx = res_id & 0xFFFF
    lang = (lang or "").lower()
    region = (region or "").upper()
    pos = hsz
    end = min(len(arsc), total or len(arsc))
    gstrings = []
    while pos + 8 <= end:
        ctyp, _chsz, csz = struct.unpack_from("<HHI", arsc, pos)
        if csz < 8:
            break
        if ctyp == _RES_STRING_POOL_TYPE and not gstrings:
            gstrings = _parse_string_pool(arsc, pos)
        elif ctyp == _RES_TABLE_PACKAGE_TYPE:
            pid = struct.unpack_from("<I", arsc, pos + 8)[0]
            if pid == pkg_id:
                res = _resolve_in_package(arsc, pos, csz, type_id, entry_idx, gstrings, lang, region)
                if res:
                    return res
        pos += csz
    return ""


def zip_tail_info(tail: bytes) -> dict:
    idx = tail.rfind(b"PK\x05\x06")
    if idx < 0 or idx + 22 > len(tail):
        return {}
    try:
        _disk, _cd_disk, _n_disk, entries, cd_size, cd_offset, clen = struct.unpack_from(
            "<HHHHIIH", tail, idx + 4)
    except struct.error:
        return {}
    if cd_offset == 0xFFFFFFFF or cd_size == 0xFFFFFFFF or entries == 0xFFFF or cd_size < 46:
        return {}
    eocd_end = idx + 22 + clen
    if eocd_end > len(tail):
        return {}
    trailing = len(tail) - eocd_end
    if trailing > 64:
        return {}
    cd_start = len(tail) - trailing - (22 + clen) - cd_size
    return {
        "cd_offset": cd_offset, "cd_size": cd_size, "entries": entries,
        "cd_start": cd_start if cd_start >= 0 else -1,
    }


def zip_directory_info(tail: bytes, file_size: int) -> tuple:
    info = zip_tail_info(tail)
    if not info or info["cd_offset"] + info["cd_size"] > file_size:
        return 0, 0, 0
    return info["cd_offset"], info["cd_size"], info["entries"]


def parse_central_directory(cd: bytes, wanted=None) -> dict:
    out = {}
    pos, n = 0, len(cd)
    while pos + 46 <= n:
        if cd[pos:pos + 4] != b"PK\x01\x02":
            break
        try:
            method = struct.unpack_from("<H", cd, pos + 10)[0]
            csize, usize, fnlen, extralen, clen = struct.unpack_from("<IIHHH", cd, pos + 20)
            local_off = struct.unpack_from("<I", cd, pos + 42)[0]
        except struct.error:
            break
        name = cd[pos + 46:pos + 46 + fnlen].decode("utf-8", "replace")
        if csize != 0xFFFFFFFF and local_off != 0xFFFFFFFF and (wanted is None or name in wanted):
            out[name] = (local_off, csize, method, usize)
        pos += 46 + fnlen + extralen + clen
    return out


def inflate_entry(raw: bytes, csize: int, method: int) -> bytes:
    if len(raw) < 30 or raw[:4] != b"PK\x03\x04":
        return b""
    try:
        fnlen, extralen = struct.unpack_from("<HH", raw, 26)
    except struct.error:
        return b""
    start = 30 + fnlen + extralen
    comp = raw[start:start + csize]
    if len(comp) < csize:
        return b""
    if method == 0:
        return comp
    if method == 8:
        try:
            return zlib.decompressobj(-15).decompress(comp)
        except zlib.error:
            return b""
    return b""


def label_from_stream(data: bytes, prefer_lang: str = "zh", prefer_region: str = "CN") -> str:
    if not data:
        return ""
    pos, n = 0, len(data)
    manifest = None
    arsc = None
    while pos + 30 <= n:
        if data[pos:pos + 4] != b"PK\x03\x04":
            nxt = data.find(b"PK\x03\x04", pos + 1)
            if nxt < 0:
                break
            pos = nxt
            continue
        try:
            _ver, flags, method, _t, _d, _crc, csize, _usize, fnlen, extralen = struct.unpack_from(
                "<HHHHHIIIHH", data, pos + 4)
        except struct.error:
            break
        if (flags & 0x08) or csize == 0xFFFFFFFF or _usize == 0xFFFFFFFF:
            break
        name_start = pos + 30
        data_start = name_start + fnlen + extralen
        if data_start + csize > n:
            break
        name = data[name_start:name_start + fnlen].decode("utf-8", "replace")
        if name in ("AndroidManifest.xml", "resources.arsc"):
            comp = data[data_start:data_start + csize]
            if method == 0:
                raw = comp
            elif method == 8:
                try:
                    raw = zlib.decompress(comp, -15)
                except zlib.error:
                    raw = b""
            else:
                raw = b""
            if name == "AndroidManifest.xml":
                manifest = raw
            else:
                arsc = raw
            if manifest is not None:
                label = parse_manifest_label(manifest, arsc, prefer_lang, prefer_region)
                if label:
                    return label
        pos = data_start + csize
    if manifest is not None:
        try:
            return parse_manifest_label(manifest, arsc, prefer_lang, prefer_region)
        except Exception:  # noqa: BLE001
            return ""
    return ""


def apk_label(apk_path: str, prefer_lang: str = "zh", prefer_region: str = "CN") -> str:
    try:
        with zipfile.ZipFile(apk_path) as zf:
            names = set(zf.namelist())
            if "AndroidManifest.xml" not in names:
                return ""
            manifest = zf.read("AndroidManifest.xml")
            arsc = zf.read("resources.arsc") if "resources.arsc" in names else None
    except (OSError, zipfile.BadZipFile, KeyError, RuntimeError):
        return ""
    try:
        return parse_manifest_label(manifest, arsc, prefer_lang, prefer_region) or ""
    except Exception:  # noqa: BLE001 - 解析失败不应影响主流程
        return ""
