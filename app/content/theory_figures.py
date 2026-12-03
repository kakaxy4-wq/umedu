"""Иллюстрации для директивы @fig в теории 8 класса."""
from html import escape


def _figure(height, caption, alt, drawing):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 {height}" '
           f'role="img" aria-label="{escape(alt)}"><title>{escape(caption)}</title>'
           f'{drawing.strip()}</svg>')
    return {"svg": svg, "caption": caption, "alt": alt}


FIGURES = {
    "geom-parallelogram": _figure(
        140, "Диагонали параллелограмма делятся точкой O пополам",
        "В параллелограмме ABCD стороны AB и CD параллельны, как и BC и AD. "
        "Одна засечка отмечает равные AO и OC, две — равные BO и OD.",
        """
        <path d="M30 105 L72 35 H210 L168 105 Z"/>
        <path d="M96 30 l6 5 -6 5 M96 100 l6 5 -6 5"/>
        <g transform="translate(51 70) rotate(-59)">
          <path d="M-5 -4 l5 4 -5 4 M1 -4 l5 4 -5 4"/>
        </g>
        <g transform="translate(189 70) rotate(-59)">
          <path d="M-5 -4 l5 4 -5 4 M1 -4 l5 4 -5 4"/>
        </g>
        <path class="aux" d="M30 105 L210 35 M72 35 L168 105"/>
        <g class="acc">
          <path d="M73 82.5 l4 10 M163 47.5 l4 10"/>
          <path d="M91 55 l6 -8 M95 58 l6 -8 M139 90 l6 -8 M143 93 l6 -8"/>
        </g>
        <circle class="point" cx="120" cy="70" r="2.5"/>
        <g class="var">
          <text x="24" y="123">A</text><text x="68" y="24">B</text>
          <text x="214" y="24">C</text><text x="173" y="123">D</text>
          <text x="122" y="58">O</text>
        </g>
        """),
    "geom-similar": _figure(
        146, "Соответственные стороны относятся как 2 к 3",
        "У треугольников ABC и A₁B₁C₁ равны соответствующие углы. Катеты и гипотенуза "
        "первого равны 3, 4 и 5, второго — 4,5, 6 и 7,5.",
        """
        <path d="M24 99 V54 L84 99 Z M136 99 V31.5 L226 99 Z"/>
        <g class="acc">
          <path d="M24 91 h8 v8 M136 91 h8 v8"/>
          <path d="M69 99 A15 15 0 0 1 72 90 M211 99 A15 15 0 0 1 214 90"/>
          <path d="M24 66 A12 12 0 0 0 33.6 61.2 M24 70 A16 16 0 0 0 36.8 63.6
                   M136 43.5 A12 12 0 0 0 145.6 38.7 M136 47.5 A16 16 0 0 0 148.8 41.1"/>
        </g>
        <g class="var">
          <text x="19" y="117">A</text><text x="89" y="117">B</text><text x="21" y="43">C</text>
          <text x="129" y="117">A₁</text><text x="225" y="117">B₁</text><text x="133" y="21">C₁</text>
        </g>
        <text x="11" y="81">3</text><text x="54" y="117">4</text><text x="61" y="68">5</text>
        <text x="117" y="69">4,5</text><text x="181" y="117">6</text><text x="189" y="56">7,5</text>
        """),
    "geom-circle": _figure(
        160, "Касательная PA и два угла, опирающиеся на дугу AB",
        "Радиус OA перпендикулярен касательной PA. Хорды CA и CB образуют вписанный угол ACB. "
        "Центральный угол AOB опирается на ту же дугу AB и вдвое больше.",
        """
        <circle cx="110" cy="80" r="52"/>
        <path d="M162 16 V140 M110 132 L78.8 38.4 L162 80"/>
        <path d="M162 80 H110 V132"/>
        <path class="acc" d="M162 80 A52 52 0 0 1 110 132
                 M152 80 v10 h10 M124 80 A14 14 0 0 1 110 94
                 M93.1 45.6 A16 16 0 0 1 83.9 53.6"/>
        <g class="point">
          <circle cx="162" cy="140" r="2.5"/><circle cx="162" cy="80" r="2.5"/>
          <circle cx="110" cy="80" r="2.5"/>
        </g>
        <g class="var">
          <text x="177" y="145">P</text><text x="177" y="85">A</text>
          <text x="110" y="151">B</text><text x="66" y="34">C</text>
          <text x="108" y="72">O</text>
        </g>
        """),
    "phys-melting": _figure(
        162, "При плавлении температура льда остаётся на уровне 0 °C",
        "Температура льда растёт до нуля. Пока лёд тает, график горизонтален. "
        "После полного плавления температура воды снова растёт.",
        """
        <path d="M33 18 V136 H228 M29 24 l4 -6 4 6 M222 132 l6 4 -6 4"/>
        <path class="aux" d="M33 78 H72"/>
        <path d="M33 124 L72 78 M153 78 L219 28"/>
        <path class="acc" d="M72 78 H153"/>
        <text class="var" x="19" y="14">t, °C</text><text class="var" x="226" y="155">τ</text>
        <text x="20" y="83">0</text>
        <text class="accent-text" x="112" y="68">плавление</text>
        <text x="74" y="116">лёд</text>
        <text x="198" y="68" transform="rotate(-37 198 68)">нагревание</text>
        """),
    "phys-circuit": _figure(
        166, "Амперметр в цепи, вольтметр на выводах лампы",
        "Источник, ключ, амперметр и лампа включены последовательно. Вольтметр соединён "
        "с двумя узлами по обе стороны лампы. Ключ показан разомкнутым.",
        """
        <path d="M46 69 H23 V134 H60 M68 134 H126 M157 134 H216 V69 H169 M137 69 H78"/>
        <path d="M60 120 V148 M68 127 V141 M128 132 l22 -16"/>
        <circle cx="128" cy="134" r="2.3"/><circle cx="155" cy="134" r="2.3"/>
        <circle cx="153" cy="69" r="16"/><path d="M142 58 l22 22 M142 80 l22 -22"/>
        <circle class="acc" cx="62" cy="69" r="16"/>
        <path class="acc" d="M109 69 V25 H137 M169 25 H196 V69"/>
        <circle class="acc" cx="153" cy="25" r="16"/>
        <circle class="point" cx="109" cy="69" r="2.5"/><circle class="point" cx="196" cy="69" r="2.5"/>
        <text class="accent-text" x="62" y="74">A</text><text class="accent-text" x="153" y="30">V</text>
        <text x="47" y="119">+</text><text x="81" y="119">−</text>
        """),
    "phys-series-parallel": _figure(
        130, "Последовательное и параллельное соединение резисторов",
        "Слева ток проходит через R₁ и R₂ поочерёдно. Справа резисторы подключены "
        "к одной паре узлов, поэтому напряжения на них равны.",
        """
        <path d="M6 67 H20 M49 67 H66 M95 67 H110"/>
        <path d="M20 61 h29 v12 H20 Z M66 61 h29 v12 H66 Z"/>
        <path d="M132 67 H146 V38 H168 M199 38 H220 V87 H199
                 M168 87 H146 V67 M220 67 H234"/>
        <path d="M168 32 h31 v12 h-31 Z M168 81 h31 v12 h-31 Z"/>
        <circle class="point" cx="146" cy="67" r="2.5"/><circle class="point" cx="220" cy="67" r="2.5"/>
        <g class="var">
          <text x="34" y="51">R₁</text><text x="80" y="51">R₂</text>
          <text x="183" y="23">R₁</text><text x="183" y="72">R₂</text>
        </g>
        <text class="accent-text" x="58" y="118">I одинаков</text>
        <text class="accent-text" x="184" y="118">U одинаково</text>
        """),
    "phys-reflection": _figure(
        152, "Углы падения и отражения отсчитывают от нормали",
        "Падающий луч направлен к зеркалу, отражённый — от него. Нормаль перпендикулярна зеркалу "
        "и образует с лучами равные углы α и β.",
        """
        <path d="M22 107 H218 M40 108 l-7 7 M64 108 l-7 7 M88 108 l-7 7 M112 108 l-7 7
                 M136 108 l-7 7 M160 108 l-7 7 M184 108 l-7 7 M208 108 l-7 7"/>
        <path class="aux" d="M120 15 V107"/>
        <path d="M31 25 L120 107 M66 64 l10 2 -3 -10"/>
        <path class="acc" d="M120 107 L209 25 M162 75.5 l3 -10 -10 2
                 M102.3 90.7 A24 24 0 0 1 120 83 A24 24 0 0 1 137.7 90.7"/>
        <g class="var">
          <text x="103" y="70">α</text><text x="137" y="70">β</text>
          <text class="accent-text" x="120" y="140">α = β</text>
        </g>
        """),
    "chem-atom": _figure(
        166, "У атома натрия на внешней оболочке один электрон",
        "В ядре натрия-23 находятся 11 протонов и 12 нейтронов. От ядра к краю "
        "на трёх оболочках расположено соответственно 2, 8 и 1 электрон.",
        """
        <g class="aux">
          <circle cx="120" cy="83" r="39"/><circle cx="120" cy="83" r="55"/>
          <circle cx="120" cy="83" r="73"/>
        </g>
        <circle cx="120" cy="83" r="27"/>
        <text x="120" y="79">p⁺ 11</text><text x="120" y="97">n⁰ 12</text>
        <g class="electron">
          <circle cx="81" cy="83" r="3.5"/><circle cx="159" cy="83" r="3.5"/>
          <circle cx="120" cy="28" r="3.5"/><circle cx="159" cy="44" r="3.5"/>
          <circle cx="175" cy="83" r="3.5"/><circle cx="159" cy="122" r="3.5"/>
          <circle cx="120" cy="138" r="3.5"/><circle cx="81" cy="122" r="3.5"/>
          <circle cx="65" cy="83" r="3.5"/><circle cx="81" cy="44" r="3.5"/>
          <circle cx="193" cy="83" r="3.5"/>
        </g>
        """),
    "chem-mole": _figure(
        152, "Связь массы, количества вещества и молярной массы",
        "В верхней части треугольника масса m, внизу — количество вещества n и молярная масса M. "
        "Чтобы найти n, делят m на M. Чтобы найти m, умножают n на M.",
        """
        <path d="M72 12 L12 135 H132 Z M35.4 87 H108.6 M72 87 V135"/>
        <g class="var">
          <text x="72" y="72">m</text>
          <text class="accent-text" x="49" y="119">n</text><text x="95" y="119">M</text>
          <text class="accent-text" x="181" y="57">n = m/M</text>
          <text x="181" y="84">m = n · M</text><text x="181" y="111">M = m/n</text>
        </g>
        """),
}
