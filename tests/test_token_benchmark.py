"""Invariants for benchmarks/token_benchmark.py.

Competitor payloads are representative renderings, not live Maestro/Appium
captures; these tests pin the harness's internal fairness (same source
screen for every format) and the ordering claims docs/TOKEN-BENCHMARK.md
makes, not any competitor's real output size.
"""

from __future__ import annotations

import json
import pathlib
import sys
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "benchmarks"))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from _schema_check import validate  # noqa: E402
import token_benchmark as bench  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
SPEC = json.loads((ROOT / "spec" / "tools.schema.json").read_text(encoding="utf-8"))


class TokenBenchmarkTests(unittest.TestCase):
    def test_amulator_payloads_validate_against_tree_output_schema(self) -> None:
        for name, build in bench.SCREENS.items():
            screen = build()
            for render in (bench.amulator_full, bench.amulator_diff):
                with self.subTest(screen=name, render=render.__name__):
                    payload = json.loads(render(screen))
                    self.assertEqual(
                        validate(payload, SPEC["$defs"]["TreeOutput"], SPEC), [])

    def test_password_redacted_in_amulator_but_present_in_source(self) -> None:
        screen = bench.login_screen()
        self.assertIn("hunter2-secret", bench.appium_xml(screen))  # source has it
        for render in (bench.amulator_full, bench.amulator_diff):
            self.assertNotIn("hunter2-secret", render(screen))
        self.assertIn("[REDACTED]", bench.amulator_full(screen))

    def test_representative_formats_carry_every_source_node(self) -> None:
        for name, build in bench.SCREENS.items():
            screen = build()
            with self.subTest(screen=name):
                xml_root = ET.fromstring(bench.appium_xml(screen))
                self.assertEqual(len(xml_root.findall(".//node")),
                                 bench.count_nodes(screen))

                def count_maestro(node: dict) -> int:
                    return 1 + sum(count_maestro(c) for c in node["children"])

                self.assertEqual(count_maestro(json.loads(bench.maestro_json(screen))),
                                 bench.count_nodes(screen))

    def test_diff_is_smallest_and_full_beats_verbose_representatives(self) -> None:
        result = bench.run_benchmark()
        self.assertIs(result["representative_competitors"], True)
        by_screen: dict[str, dict[str, dict]] = {}
        for row in result["rows"]:
            by_screen.setdefault(row["screen"], {})[row["format"]] = row
        self.assertEqual(set(by_screen), set(bench.SCREENS))
        for screen, formats in by_screen.items():
            with self.subTest(screen=screen):
                self.assertEqual(set(formats), set(bench.FORMATS))
                diff, full = formats["amulator_diff"], formats["amulator_full"]
                self.assertLess(diff["chars"], full["chars"])
                self.assertLess(diff["tokens"], full["tokens"])
                for fmt, row in formats.items():
                    if fmt.startswith(("appium", "maestro")):
                        self.assertLess(full["chars"], row["chars"], fmt)
                        self.assertLess(full["tokens"], row["tokens"], fmt)
                        self.assertLess(diff["tokens"], row["tokens"], fmt)

    def test_diff_size_is_screen_size_independent(self) -> None:
        # The core claim: a one-step diff costs ~the same on a 10-node and a
        # 149-node screen, while every full-tree format grows with the screen.
        rows = {(r["screen"], r["format"]): r for r in bench.run_benchmark()["rows"]}
        self.assertLess(rows[("settings", "amulator_diff")]["chars"],
                        1.2 * rows[("login", "amulator_diff")]["chars"])
        self.assertGreater(rows[("settings", "amulator_full")]["chars"],
                           5 * rows[("login", "amulator_full")]["chars"])

    def test_benchmark_is_deterministic(self) -> None:
        self.assertEqual(bench.run_benchmark(), bench.run_benchmark())
        self.assertEqual(bench.amulator_full(bench.shop_screen()),
                         bench.amulator_full(bench.shop_screen()))

    def test_token_counter_labels_its_method(self) -> None:
        count, method = bench.count_tokens('{"role":"button","text":"Sign in"}')
        self.assertGreater(count, 0)
        self.assertIn(method, ("tiktoken:cl100k_base", "regex-estimate-uncalibrated"))
        self.assertEqual(bench.count_tokens(""), (0, method))

    def test_docs_token_benchmark_honesty_and_sync(self) -> None:
        doc = (ROOT / "docs" / "TOKEN-BENCHMARK.md").read_text(encoding="utf-8")
        self.assertIn("Not a live\ncompetitor measurement", doc)
        self.assertIn("sample data", doc)
        self.assertIn("not live captures", doc)
        for row in bench.run_benchmark()["rows"]:
            expected = f"| {row['screen']} ({row['source_nodes']}) | {row['format']} | {row['chars']} |"
            self.assertIn(expected, doc)


if __name__ == "__main__":
    unittest.main()
