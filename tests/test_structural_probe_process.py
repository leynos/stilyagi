"""Behaviour of the production cold-run process adapter.

``run_child_process`` is the production default for the probe's
``SubprocessRunner`` port. These tests run real child processes, so they
exercise the binary stdin pipe, the decoded text result, and the ``check``
contract itself rather than a stub runner's bookkeeping. The last test wires
that adapter through ``DEFAULT_DEPENDENCIES`` to prove the measurement path
logs a child's standard error and propagates its failure.

Run this module with:

    .venv/bin/python -m pytest tests/test_structural_probe_process.py
"""

import logging
import pathlib
import subprocess  # ruff: ignore[suspicious-subprocess-import] -- justified: asserting the adapter's subprocess failure contract and naming its result type
import sys
import textwrap

import pytest

from tests.performance import structural_probe_execution as execution
from tests.performance import structural_probe_process as child_process
from tests.support.structural_probe_stubs import (
    REPOSITORY_ROOT,
    SYNTHETIC_SOURCE,
    markdown_fixture_request,
)


def _failing_child_argv(message: str) -> list[str]:
    """Return an argv for a child that reads stdin, reports it, and exits 3."""
    program = textwrap.dedent(
        f"""\
        import sys

        payload = sys.stdin.buffer.read()
        report = {message!r}.encode("utf-8") + b":" + str(len(payload)).encode("ascii")
        sys.stderr.buffer.write(report)
        sys.exit(3)
        """,
    )
    return [sys.executable, "-c", program]


def _adapter_options() -> dict[str, object]:
    """Return the runner-port options the cold measurement supplies."""
    return {
        "cwd": pathlib.Path(REPOSITORY_ROOT),
        "input": "source",
        "check": True,
        "capture_output": True,
        "text": True,
        "encoding": "utf-8",
    }


def test_run_child_process_raises_with_decoded_stderr() -> None:
    """Raise `CalledProcessError` carrying the child's decoded streams."""
    argv = _failing_child_argv("boom")

    with pytest.raises(subprocess.CalledProcessError) as raised:
        child_process.run_child_process(argv, **_adapter_options())

    failure = raised.value
    assert failure.returncode == 3, (
        f"expected the child's exit status 3, got {failure.returncode}"
    )
    assert failure.stderr == "boom:6", (
        f"expected the decoded stderr 'boom:6', got {failure.stderr!r}"
    )
    assert not failure.output, f"expected no captured stdout, got {failure.output!r}"
    assert failure.cmd == argv, f"expected the child argv {argv!r}, got {failure.cmd!r}"


def test_run_child_process_returns_a_failing_child_when_check_is_false() -> None:
    """Return the failing child instead of raising when `check` is false."""
    argv = _failing_child_argv("soft")
    options = _adapter_options() | {"check": False}

    completed = child_process.run_child_process(argv, **options)

    assert isinstance(completed, subprocess.CompletedProcess), (
        f"expected a CompletedProcess, got {type(completed).__name__}"
    )
    assert completed.returncode == 3, (
        f"expected the child's exit status 3, got {completed.returncode}"
    )
    assert completed.stderr == "soft:6", (
        f"expected the decoded stderr 'soft:6', got {completed.stderr!r}"
    )


def test_run_child_process_replaces_invalid_utf8_in_captured_streams() -> None:
    """Decode invalid UTF-8 bytes with replacement rather than raising."""
    program = textwrap.dedent(
        """\
        import sys

        sys.stdout.buffer.write(b"out-\\xff")
        sys.stderr.buffer.write(b"err-\\xfe")
        """,
    )
    options = _adapter_options() | {"check": False}

    completed = child_process.run_child_process(
        [sys.executable, "-c", program],
        **options,
    )

    assert completed.returncode == 0, (
        f"expected a successful child, got {completed.returncode}"
    )
    assert completed.stdout == "out-�", (
        f"expected the invalid stdout byte replaced, got {completed.stdout!r}"
    )
    assert completed.stderr == "err-�", (
        f"expected the invalid stderr byte replaced, got {completed.stderr!r}"
    )


def test_cold_iteration_logs_child_stderr_through_default_dependencies(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Log a real child's stderr and propagate the default runner's failure."""
    caplog.set_level(logging.ERROR, logger=execution.__name__)
    argv = _failing_child_argv("cold boom")
    monkeypatch.setattr(execution, "_child_command", lambda _request: argv)

    with pytest.raises(subprocess.CalledProcessError) as raised:
        execution._measure_cold_iteration(markdown_fixture_request())

    failure = raised.value
    expected_stderr = f"cold boom:{len(SYNTHETIC_SOURCE.encode())}"
    assert failure.returncode == 3, (
        f"expected the child's exit status 3, got {failure.returncode}"
    )
    assert failure.stderr == expected_stderr, (
        f"expected the default runner's decoded stderr {expected_stderr!r}, "
        f"got {failure.stderr!r}"
    )
    messages = [
        record.getMessage()
        for record in caplog.records
        if record.name == execution.__name__
    ]
    assert any(
        message.startswith("cold iteration subprocess failed: mode=cold iteration=0")
        and expected_stderr in message
        for message in messages
    ), f"expected the cold failure logged at ERROR, got {messages}"
