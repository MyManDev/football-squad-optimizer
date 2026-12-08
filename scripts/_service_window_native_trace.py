"""Instrument the existing native child, without loading OR-Tools or changing its model."""

from __future__ import annotations

import json
import re
import runpy
import sys
from pathlib import Path
from time import perf_counter


def main() -> None:
    import highspy

    timings: dict[str, float] = {}
    profile = Path(sys.argv[2])
    log = profile.with_suffix(".log")

    class TracedHighs(highspy.Highs):
        def run(self):  # type: ignore[no-untyped-def]
            self.setOptionValue("log_to_console", False)
            self.setOptionValue("log_file", str(log))
            self.setOptionValue("output_flag", True)
            start = perf_counter()

            def incumbent(event):  # type: ignore[no-untyped-def]
                timings["last_incumbent"] = float(event.data_out.running_time)

            self.cbMipImprovingSolution.subscribe(incumbent)
            result = super().run()
            timings["run_wall"] = perf_counter() - start
            return result

    highspy.Highs = TracedHighs  # type: ignore[misc]
    try:
        runpy.run_path(sys.argv[1], run_name="__main__")
    finally:
        if log.exists():
            for line in log.read_text(encoding="utf-8").splitlines():
                match = re.search(
                    r"^\s*([\d.]+)\s*\((presolve|solve|postsolve)\)", line, re.IGNORECASE
                )
                if match:
                    timings[match[2].lower()] = float(match[1])
            log.unlink()
        profile.write_text(json.dumps(timings), encoding="utf-8")


if __name__ == "__main__":
    main()
