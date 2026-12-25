"""Give the autorouter per-net-class track widths.

KiCad's Specctra (DSN) export puts every net of these generated boards into the single class
"kicad_default", because their net classes exist only in the .kicad_pro file. FreeRouting then draws
supply tracks at the default signal width. split_dsn_netclasses() moves the listed nets into classes of
their own, so the routed widths match what the project file declares.
"""

from __future__ import annotations

import re

_TOKEN = re.compile(r'"[^"]*"|\S+')
_TAIL = re.compile(
    r'\(circuit\s*\(use_via\s+(?P<via>"[^"]*"|[^\s()]+)\s*\)\s*\)\s*'
    r'\(rule\s*\(width\s+(?P<width>[\d.]+)\)\s*\(clearance\s+(?P<clearance>[\d.]+)\)\s*\)\s*\)'
)
_HEAD = "(class kicad_default"


def _class_block(name: str, nets: list[str], via: str, width_um: object, clearance_um: object) -> str:
    return (
        f"(class {name} {' '.join(nets)}\n"
        f"      (circuit\n        (use_via {via})\n      )\n"
        f"      (rule\n        (width {width_um})\n        (clearance {clearance_um})\n      )\n"
        f"    )"
    )


def split_dsn_netclasses(text: str, classes: dict[str, tuple[list[str], int, int]]) -> str:
    """Return the DSN text with `classes` = {class name: (net names, width um, clearance um)} split out.

    Nets that are not listed stay in kicad_default with the width and clearance KiCad exported.
    Raises RuntimeError when the DSN does not look as expected or a listed net is missing, so a typo in
    a net name cannot silently leave a supply net at signal width.
    """
    start = text.find(_HEAD)
    if start < 0:
        raise RuntimeError("DSN has no kicad_default class")
    circuit = text.find("(circuit", start)
    tail = _TAIL.match(text, circuit) if circuit >= 0 else None
    if not tail:
        raise RuntimeError("DSN kicad_default class has an unexpected layout")

    tokens = _TOKEN.findall(text[start + len(_HEAD):circuit])
    by_name = {tok.strip('"'): tok for tok in tokens}
    via = tail.group("via")

    moved: set[str] = set()
    blocks: list[str] = []
    for name, (nets, width_um, clearance_um) in classes.items():
        missing = [n for n in nets if n not in by_name]
        if missing:
            raise RuntimeError(f"DSN has no net(s) {missing} for class {name}")
        duplicate = [n for n in nets if n in moved]
        if duplicate:
            raise RuntimeError(f"Net(s) {duplicate} listed in more than one class")
        moved.update(nets)
        blocks.append(_class_block(name, [by_name[n] for n in nets], via, width_um, clearance_um))

    rest = [tok for tok in tokens if tok.strip('"') not in moved]
    default_block = _class_block("kicad_default", rest, via, tail.group("width"), tail.group("clearance"))
    return text[:start] + "\n    ".join([default_block, *blocks]) + text[tail.end():]
