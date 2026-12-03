import io
import os

import pytest
from _pytest._io import TerminalWriter

from tests.redaction import RedactedStr, sanitize_sensitive_text


class _SanitizedLongRepr:
    def __init__(self, inner):
        self._inner = inner

    @property
    def reprcrash(self):
        crash = getattr(self._inner, "reprcrash", None)
        if crash is not None and getattr(crash, "message", None):
            crash.message = sanitize_sensitive_text(crash.message)
        return crash

    def toterminal(self, tw):
        buf = io.StringIO()
        buf_tw = TerminalWriter(file=buf)
        buf_tw.hasmarkup = getattr(tw, "hasmarkup", False)
        self._inner.toterminal(buf_tw)
        tw.write(sanitize_sensitive_text(buf.getvalue()))

    def __str__(self):
        return sanitize_sensitive_text(str(self._inner))


def _sanitize_report(report) -> None:
    if report.longrepr is not None:
        if isinstance(report.longrepr, str):
            report.longrepr = sanitize_sensitive_text(report.longrepr)
        else:
            report.longrepr = _SanitizedLongRepr(report.longrepr)
    if report.sections:
        report.sections = [
            (name, sanitize_sensitive_text(content))
            for name, content in report.sections
        ]


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    _sanitize_report(report)


def pytest_collectreport(report):
    _sanitize_report(report)


@pytest.fixture(scope="session")
def test_database_url():
    value = os.environ.get("TEST_DATABASE_URL")
    if not value:
        pytest.fail("TEST_DATABASE_URL is required for PostgreSQL integration tests")
    return RedactedStr(value)
