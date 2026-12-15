"""Size/RAM gate tests: budgets fail loudly, RAM parse, missing files."""

import pathlib
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import size_ram_gate as gate  # noqa: E402


class GateTest(unittest.TestCase):
    def test_vmrss_parse(self):
        self.assertEqual(gate.parse_vmrss_kib("Name:\tx\nVmRSS:\t  10752 kB\n"), 10752)
        self.assertIsNone(gate.parse_vmrss_kib("Name:\tx\n"))

    def test_size_pass_and_fail(self):
        with tempfile.TemporaryDirectory() as d:
            small = pathlib.Path(d, "small.bin")
            small.write_bytes(b"x" * 1024)
            big = pathlib.Path(d, "big.bin")
            big.write_bytes(b"x" * (2 * gate.MIB))
            self.assertEqual(gate.main([str(small)]), 0)
            self.assertEqual(gate.main(["--max-download-mib", "1", str(big)]), 1)
            self.assertEqual(gate.main([str(pathlib.Path(d, "missing"))]), 1)

    def test_dir_counts_as_unpacked(self):
        with tempfile.TemporaryDirectory() as d:
            pathlib.Path(d, "a.bin").write_bytes(b"x" * (2 * gate.MIB))
            self.assertEqual(gate.main(["--max-unpacked-mib", "1", d]), 1)
            self.assertEqual(gate.main([d]), 0)


if __name__ == "__main__":
    unittest.main()
