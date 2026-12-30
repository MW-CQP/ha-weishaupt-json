"""Rechenfunktionen des Dashboards, ausgeführt mit Node."""

from pathlib import Path
import shutil
import subprocess

import pytest

PANEL = Path(__file__).parents[1] / "custom_components/weishaupt_wtc/frontend/heizung.js"
CHECKS = """
const assert = require("node:assert");
const text = "00:00 Absenk, 05:30 Komfort, 23:00 Absenk";
assert.equal(parseDay(text).length, 96);
assert.equal(formatDay(parseDay(text)), text);
assert.equal(formatDay(parseDay(text).fill("Normal", 22, 40)),
  "00:00 Absenk, 05:30 Normal, 10:00 Komfort, 23:00 Absenk");
assert.deepEqual(parseDay(""), []);
// Diagramm der Anleitung 83309301: [außen, Steilheit, Verschiebung, Vorlauf]
for (const [outside, slope, shift, flow] of
  [[0, 10, 7, 47.8], [-20, 10, 7, 60], [10, 10, 0, 32.8], [0, 5, 0, 30.3], [0, 17.5, 7, 63.8]]) {
  assert.ok(Math.abs(flowTarget(outside, 21, slope, shift, 0, 80) - flow) < 2);
}
assert.deepEqual(niceTicks(136.4), [0, 50, 100, 150]);
assert.deepEqual(niceTicks(24332), [0, 5000, 10000, 15000, 20000, 25000]);
assert.deepEqual(niceTicks(0).length, 2);
assert.equal(flowTarget(20, 21, 10, 8, 35, 65), 35);
assert.equal(flowTarget(-30, 21, 20, 8, 35, 65), 65);
"""


@pytest.mark.skipif(not shutil.which("node"), reason="Node fehlt")
def test_panel_functions():
    shim = "globalThis.HTMLElement = class {}; globalThis.customElements = { define() {} };"
    code = shim + PANEL.read_text(encoding="utf-8") + CHECKS
    subprocess.run(["node", "-"], input=code.encode(), check=True, timeout=30)
