"""Проверка статических SVG из банков заданий и рисунков к теории."""
import math
import re
import xml.etree.ElementTree as ET


_FIGURE_NS = "http://www.w3.org/2000/svg"
_FIGURE_TAGS = frozenset(("svg", "g", "line", "polyline", "polygon", "circle", "ellipse", "rect", "path",
                          "text", "title", "desc"))
_FIGURE_URL_ATTRS = frozenset(("href", "src"))


def _js_free(value):
    """«javascript:» ищем без пробелов и управляющих символов: браузеры их в схеме ссылки игнорируют."""
    return "javascript:" not in re.sub(r"[\s\x00-\x1f\x7f]+", "", str(value or "")).lower()


def _viewbox_ok(vb):
    parts = re.split(r"[\s,]+", str(vb or "").strip())
    if len(parts) != 4:
        return False
    try:
        x, y, w, h = (float(p) for p in parts)
    except ValueError:
        return False
    return all(math.isfinite(v) for v in (x, y, w, h)) and w != 0 and h != 0


def _qname(name):
    """'{пространство}локальное-имя' → (пространство, локальное-имя); без пространства → ('', name)."""
    if name.startswith("{"):
        ns, _, local = name[1:].partition("}")
        return ns, local
    return "", name


def figure_ok(svg):
    """True, только если это безопасный статический SVG с корнем <svg xmlns viewBox>. Никогда не бросает.
    Строка попадает в HTML как есть (|safe), поэтому проверяем и то, как её разберёт HTML-парсер:
    корень без префикса (<svg:svg> он не узнает), только теги из белого списка — «выбивающие» из SVG
    HTML-теги (p, div, br…) в него не входят."""
    s = str(svg or "").strip()
    # DOCTYPE/сущности/CDATA и инструкции обработки банку не нужны — не разбираем их вовсе
    if not s or "<!" in s or "<?" in s or not _js_free(s) or not re.match(r"<svg[\s>]", s):
        return False
    try:
        root = ET.fromstring(s)
    except (ET.ParseError, ValueError):
        return False
    if root.tag != "{%s}svg" % _FIGURE_NS or not _viewbox_ok(root.get("viewBox")):
        return False
    for el in root.iter():
        ns, name = _qname(el.tag if isinstance(el.tag, str) else "")
        if ns != _FIGURE_NS or name.lower() not in _FIGURE_TAGS:
            return False
        for k, v in el.attrib.items():
            attr = _qname(k)[1].lower()
            if attr.startswith("on") or attr in _FIGURE_URL_ATTRS or not _js_free(v):
                return False
    return True
