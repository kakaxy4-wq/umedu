"""Статические SVG к заданиям по геометрии 8 класса."""
from html import escape
from math import hypot


def _figure(height, title, description, drawing):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="bank-figure" viewBox="0 0 240 {height}" '
            f'role="img" aria-label="{escape(description)}"><title>{escape(title)}</title>'
            f'{drawing.strip()}</svg>')


def _radius_and_tangent():
    ox, oy, radius = 108, 96, 48
    ay = oy - radius
    px = ox + radius * 8 / 6
    return _figure(
        154, "Радиус и касательная",
        "Радиус OA равен 6, расстояние OP равно 10. У точки касания A отмечен прямой угол. Найти PA.",
        f"""
        <circle cx="{ox}" cy="{oy}" r="{radius}"/>
        <line x1="{ox}" y1="{oy}" x2="{ox}" y2="{ay}"/>
        <line x1="{ox}" y1="{oy}" x2="{px}" y2="{ay}"/>
        <line class="acc" x1="{ox}" y1="{ay}" x2="{px}" y2="{ay}"/>
        <path d="M{ox} {ay + 8} h8 v-8"/>
        <g class="point">
          <circle cx="{ox}" cy="{oy}" r="2"/><circle cx="{ox}" cy="{ay}" r="2"/>
          <circle cx="{px}" cy="{ay}" r="2"/>
        </g>
        <g class="var">
          <text x="96" y="106">O</text><text x="108" y="38">A</text><text x="185" y="52">P</text>
        </g>
        <text x="96" y="76">6</text><text x="134" y="99">10</text>
        <text class="accent-text" x="140" y="40">?</text>
        """)


def _two_tangents():
    ox, oy, radius = 93, 78, 60
    # Единичные радиусы (3/5, ±4/5). Касательные пересекают ось симметрии на расстоянии r / (3/5).
    tx = ox + radius * 3 / 5
    top, bottom = oy - radius * 4 / 5, oy + radius * 4 / 5
    px = ox + radius * 5 / 3
    return _figure(
        154, "Две касательные из одной точки",
        "Верхняя касательная равна 14. Знаком вопроса отмечена нижняя касательная из той же точки. "
        "К точкам касания проведены радиусы.",
        f"""
        <circle cx="{ox}" cy="{oy}" r="{radius}"/>
        <line class="aux" x1="{ox}" y1="{oy}" x2="{tx}" y2="{top}"/>
        <line class="aux" x1="{ox}" y1="{oy}" x2="{tx}" y2="{bottom}"/>
        <line x1="{tx}" y1="{top}" x2="{px}" y2="{oy}"/>
        <line class="acc" x1="{tx}" y1="{bottom}" x2="{px}" y2="{oy}"/>
        <path d="M{tx - 6} {top + 8} l8 6 6 -8 M{tx - 6} {bottom - 8} l8 -6 6 8"/>
        <g class="point">
          <circle cx="{ox}" cy="{oy}" r="2"/><circle cx="{px}" cy="{oy}" r="2"/>
          <circle cx="{tx}" cy="{top}" r="2"/><circle cx="{tx}" cy="{bottom}" r="2"/>
        </g>
        <text x="168" y="44">14</text><text class="accent-text" x="168" y="122">?</text>
        """)


def _inscribed_angle():
    ox, oy, radius = 120, 84, 60
    ax, bx = ox - radius, ox + radius
    # (3/5, −4/5) — единичный вектор, поэтому OC в точности равен радиусу.
    cx, cy = ox + radius * 3 / 5, oy - radius * 4 / 5
    arc_radius = hypot(12, 6)
    return _figure(
        154, "Вписанный угол ACB",
        "AB — диаметр окружности. Вершина C лежит на окружности. Найти угол между хордами CA и CB.",
        f"""
        <circle cx="{ox}" cy="{oy}" r="{radius}"/>
        <polygon points="{ax},{oy} {bx},{oy} {cx},{cy}"/>
        <circle class="point" cx="{ox}" cy="{oy}" r="2"/>
        <path class="acc" d="M{cx - 12} {cy + 6} a{arc_radius} {arc_radius} 0 0 0 18 6"/>
        <text class="accent-text" x="146" y="68">?</text>
        <g class="var">
          <text x="48" y="89">A</text><text x="192" y="89">B</text><text x="164" y="29">C</text>
        </g>
        """)


FIGURES = {
    "jg8qd-04": _figure(
        150, "Диагонали параллелограмма ABCD",
        "Диагонали AC и BD пересекаются в точке O. AO равен 5. Выделена искомая диагональ AC.",
        """
        <polygon points="32,108 76,32 208,32 164,108"/>
        <path class="aux" d="M76 32 L164 108"/>
        <path class="acc" d="M32 108 L208 32"/>
        <circle class="point" cx="120" cy="70" r="2.5"/>
        <g class="var">
          <text x="23" y="122">A</text><text x="72" y="24">B</text>
          <text x="216" y="27">C</text><text x="173" y="122">D</text>
          <text x="119" y="56">O</text>
        </g>
        <text x="79" y="79">5</text><text class="accent-text" x="103" y="129">AC = ?</text>
        """),
    "jg8qd-09": _figure(
        128, "Средняя линия трапеции",
        "Основания трапеции равны 8 и 14. Между серединами боковых сторон выделена средняя линия.",
        """
        <polygon points="36,100 72,32 168,32 204,100"/>
        <path class="acc" d="M54 66 H186"/>
        <text x="120" y="24">8</text><text x="120" y="118">14</text>
        <text class="accent-text" x="120" y="58">?</text>
        """),
    "jg8qd-13": _figure(
        154, "Сторона и диагональ прямоугольника",
        "Вертикальная сторона равна 6, диагональ равна 10. Выделена искомая горизонтальная сторона.",
        """
        <rect x="52" y="20" width="136" height="102"/>
        <path d="M52 20 L188 122 M52 112 h10 v10"/>
        <path class="acc" d="M52 122 H188"/>
        <text x="40" y="76">6</text><text x="120" y="56">10</text>
        <text class="accent-text" x="120" y="141">?</text>
        """),
    "jg8qd-14": _figure(
        164, "Диагонали и сторона ромба",
        "Вертикальная диагональ целиком равна 6, горизонтальная — 8. Выделена искомая сторона ромба.",
        """
        <polygon points="56,70 120,22 184,70 120,118"/>
        <path d="M56 70 H184 M120 22 V118 M120 78 h8 v-8"/>
        <path class="acc" d="M120 22 L184 70"/>
        <path class="aux" d="M42 22 H115 M42 118 H115 M56 75 V133 M184 75 V133"/>
        <path stroke-width="1" d="M37 22 V118 M33 22 h8 M33 118 h8 M56 138 H184 M56 134 v8 M184 134 v8"/>
        <text x="25" y="75">6</text><text x="120" y="156">8</text>
        <text class="accent-text" x="160" y="38">?</text>
        """),
    "jg8sm-01": _figure(
        148, "Средняя линия треугольника",
        "Основание треугольника равно 16. Его средней линией соединены середины боковых сторон.",
        """
        <polygon points="32,118 96,22 208,118"/>
        <path class="acc" d="M64 70 H152"/>
        <g class="point"><circle cx="64" cy="70" r="2"/><circle cx="152" cy="70" r="2"/></g>
        <text x="120" y="137">16</text><text class="accent-text" x="108" y="62">?</text>
        """),
    "jg8sm-10": _figure(
        128, "Соответственные стороны подобных треугольников",
        "Левые стороны подобных треугольников равны 6 и 10. Основанию 9 меньшего соответствует "
        "выделенное основание большего.",
        """
        <polygon points="18,96 46.8,57.6 90,96"/>
        <polygon points="104,96 152,32 224,96"/>
        <path class="acc" d="M104 96 H224"/>
        <path d="M30 96 A12 12 0 0 0 25.2 86.4 M116 96 A12 12 0 0 0 111.2 86.4"/>
        <text x="22" y="75">6</text><text x="115" y="62">10</text>
        <text x="54" y="115">9</text><text class="accent-text" x="164" y="115">?</text>
        """),
    "jg8cr-01": _radius_and_tangent(),
    "jg8cr-02": _two_tangents(),
    "jg8cr-04": _inscribed_angle(),
}
