"""Write test totals and grouped skip reasons to the GitHub Actions summary."""

import html
import os
import platform
import sys
from collections import Counter
from pathlib import Path
from xml.etree import ElementTree


def summarize(report, suite):
    heading = f"### {suite} · {platform.system()} · Python {platform.python_version()}"
    if not report.is_file():
        return f"{heading}\n\nNo test results were produced.\n"
    cases = ElementTree.parse(report).findall(".//testcase")
    skipped = Counter()
    failures = errors = 0
    for test in cases:
        reason = test.find("skipped")
        if reason is not None:
            skipped[reason.get("message", "No reason supplied")] += 1
        else:
            failures += test.find("failure") is not None
            errors += test.find("error") is not None
    passed = len(cases) - skipped.total() - failures - errors
    return "\n".join(
        [
            heading,
            "",
            f"{passed} passed · {skipped.total()} skipped · {failures} failed · {errors} errors",
            "",
            *(
                f"- {count} × {html.escape(reason)}"
                for reason, count in sorted(skipped.items())
            ),
            "",
        ]
    )


if __name__ == "__main__":
    report = summarize(Path(sys.argv[1]), sys.argv[2])
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(report)
