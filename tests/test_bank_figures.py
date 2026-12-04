"""Доступность рисунков банка и соответствие числовых подписей условию."""
from collections import Counter
from decimal import Decimal
from math import dist
import re
import xml.etree.ElementTree as ET

import pytest

from app.content.junior_tasks import TASKS
from app.figure_safe import figure_ok


SVG = "{http://www.w3.org/2000/svg}"
NUMBER = re.compile(r"(?<!\w)[+−-]?\d+(?:[.,]\d+)?")
ILLUSTRATED = {task["id"]: task for task in TASKS if task.get("figure")}
# Только числа из условий, с учётом количества подписей.
GIVENS = {
    "jg8qd-04": [5], "jg8qd-09": [8, 14], "jg8qd-13": [6, 10], "jg8qd-14": [6, 8],
    "jg8sm-01": [16], "jg8sm-10": [6, 9, 10],
    "jg8cr-01": [6, 10], "jg8cr-02": [14], "jg8cr-04": [],
}


def _number(value):
    return Decimal(value.replace(",", ".").replace("−", "-"))


def _labels(root):
    return Counter(_number(value) for label in root.iter(SVG + "text")
                   for value in NUMBER.findall("".join(label.itertext())))


@pytest.mark.parametrize("tid", ILLUSTRATED)
def test_bank_figure(tid):
    task = ILLUSTRATED[tid]
    svg = task["figure"]
    root = ET.fromstring(svg)
    assert figure_ok(svg)
    assert "javascript:" not in svg.lower()
    assert root.get("role") == "img"
    assert root.get("aria-label", "").strip()
    assert root.findtext(SVG + "title", "").strip()

    labels = _labels(root)
    for accepted in task["accept"]:
        if NUMBER.fullmatch(accepted):
            answer = _number(accepted)
            # У двух касательных длина первой (14) дана. Вторая остаётся со знаком вопроса.
            allowed = 1 if tid == "jg8cr-02" and answer == 14 else 0
            assert labels[answer] <= allowed


@pytest.mark.parametrize("tid", GIVENS)
def test_grade8_figure_scale_and_labels(tid):
    root = ET.fromstring(ILLUSTRATED[tid]["figure"])
    assert float(root.attrib["viewBox"].split()[2]) == 240
    assert _labels(root) == Counter(GIVENS[tid])
    assert any("?" in label.text for label in root.iter(SVG + "text"))


def test_rectangle_side_ratio():
    root = ET.fromstring(ILLUSTRATED["jg8qd-13"]["figure"])
    rect = root.find(SVG + "rect")
    height, width = (float(rect.attrib[key]) for key in ("height", "width"))
    assert width / height == pytest.approx(8 / 6)


def test_inscribed_angle_on_diameter():
    root = ET.fromstring(ILLUSTRATED["jg8cr-04"]["figure"])
    circle = root.find(SVG + "circle")
    center = tuple(float(circle.attrib[key]) for key in ("cx", "cy"))
    radius = float(circle.attrib["r"])
    triangle = root.find(SVG + "polygon")
    a, b, c = [tuple(map(float, pair.split(","))) for pair in triangle.attrib["points"].split()]
    for vertex in (a, b, c):
        assert dist(center, vertex) == pytest.approx(radius)
    assert dist(a, b) == pytest.approx(2 * radius)
