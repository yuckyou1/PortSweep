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
        return f"{heading}\n\nNo test results were produced.\n", []
    cases = ElementTree.parse(report).findall(".//testcase")
    skipped = Counter()
    failed_tests = []
    failures = errors = 0
    for test in cases:
        if (skip := test.find("skipped")) is not None:
            skipped[skip.get("message", "No reason supplied")] += 1
        elif test.find("error") is not None or test.find("failure") is not None:
            error = test.find("error") is not None
            errors += error
            failures += not error
            name = f"{test.get('classname', '')}::{test.get('name', '')}"
            failed_tests.append(" ".join(name.split())[:240])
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
    ), failed_tests


if __name__ == "__main__":
    suite = sys.argv[2]
    report, failed_tests = summarize(Path(sys.argv[1]), suite)
    with Path(os.environ["GITHUB_STEP_SUMMARY"]).open("a", encoding="utf-8") as summary:
        summary.write(report)
        if failed_tests:
            summary.write("\nFailed test identifiers (first ten)\n\n")
            for name in failed_tests[:10]:
                summary.write(f"- {html.escape(name)}\n")
    # GitHub exposes run annotations separately from authenticated job logs.
    details = " | ".join(
        row.removeprefix("- ") for row in report.splitlines()[2:] if row
    )
    details = details.replace("·", "/").replace("×", "x").replace("%", "%25")
    title = f"{suite} {platform.system()} Python {platform.python_version()}"
    print(f"::notice title={title}::{details}")
    if failed_tests:
        identifiers = " | ".join(failed_tests[:10]).replace("%", "%25")
        print(f"::notice title=Failed tests {title}::{identifiers}")
