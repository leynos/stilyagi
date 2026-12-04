"""Real-process coverage for the probe's cold source transport.

The parent sends each cold iteration's source on standard input behind
``--text=-``. These tests exercise the actual process boundary, where argv
cannot carry NUL characters or text larger than the platform's per-argument
limit, and where a child stream encoding such as Latin-1 would otherwise
change the measured text. A recorder inside the child reports the exact text
and syntax it received, so the assertions cover the payload rather than only a
successful exit.

Run this module with:

    .venv/bin/python -m pytest tests/test_structural_probe_transport.py
"""

import io
import json
import os
import pathlib
import subprocess  # ruff: ignore[suspicious-subprocess-import] -- justified: exercising the documented child-run CLI in a real interpreter
import sys
import textwrap

import pytest
from stilyagi import model

from tests.performance import structural_probe
from tests.performance import structural_probe_boundary as boundary
from tests.performance import structural_probe_execution as execution
from tests.performance import structural_probe_process as child_process
from tests.support.assertions import assert_with_context
from tests.support.structural_probe_stubs import MARKDOWN_PATH

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[1]


def _run_child(
    argv: list[str],
    *,
    source: str,
    child_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run one child with UTF-8 source bytes on a binary stdin pipe.

    Text-mode stdin would translate newlines on Windows and alter the very
    bytes these tests check, so the recorder could fail independently of the
    production adapter.

    Returns
    -------
    subprocess.CompletedProcess[bytes]
        The completed child, whose streams are still undecoded bytes.
    """
    completed = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] -- justified: fixed argv over the child module or a test wrapper; no user input reaches a shell
        argv,
        input=source.encode("utf-8"),
        cwd=REPOSITORY_ROOT,
        capture_output=True,
        check=False,
        env={**os.environ, **(child_env or {})},
    )
    assert completed.returncode == 0, completed.stderr.decode("utf-8", "replace")
    return completed


#: Child program that replaces the extractor with a recorder and reports the
#: exact text and syntax it received. The recorder lives in the child, so the
#: test observes the real stdin decode rather than the parent's copy.
_CHILD_RECORDER = textwrap.dedent(
    """\
    import json
    import sys

    from tests.performance import structural_probe as probe
    from tests.performance import structural_probe_execution as execution

    recorded = []

    def record(text, syntax):
        recorded.append([text, syntax.value])
        return 1

    execution.measure_extraction = record
    probe.main(sys.argv[1:])
    sys.stdout.flush()
    sys.stdout.buffer.write(
        b'RECORDED=' + json.dumps(recorded).encode('utf-8') + b'\\n')
    sys.stdout.buffer.flush()
    """,
)


def test_child_run_reads_the_source_from_stdin(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Read `--text=-` from standard input and hand it to the extractor."""
    text = "# From standard input\n"
    recorded: list[tuple[str, model.Syntax]] = []

    def record_extraction(source: str, syntax: model.Syntax) -> int:
        """Record the measured source and syntax and report a fixed duration."""
        recorded.append((source, syntax))
        return 5

    monkeypatch.setattr(execution, "measure_extraction", record_extraction)
    monkeypatch.setattr(sys, "stdin", io.StringIO(text))

    exit_code = structural_probe.main([
        "--child-run",
        "--source",
        str(MARKDOWN_PATH),
        f"{execution.TEXT_FLAG}={execution.STDIN_TEXT_SENTINEL}",
        "--syntax",
        model.Syntax.RUST_DOC_COMMENT.value,
    ])

    assert exit_code == 0, f"expected exit_code == 0, got {exit_code}"
    assert_with_context(
        recorded == [(text, model.Syntax.RUST_DOC_COMMENT)],
        f"expected the stdin text and syntax, got {recorded!r}",
    )
    payload = json.loads(capsys.readouterr().out)
    assert_with_context(
        payload["duration_ns"] == 5,
        f"expected the recorded duration, got {payload['duration_ns']!r}",
    )


@pytest.mark.parametrize(
    "source",
    ["before\x00after", "x" * 200_000],
    ids=["embedded-nul", "larger-than-argv-limit"],
)
def test_child_run_measures_text_argv_cannot_carry(source: str) -> None:
    """Carry NUL and oversized text across a real process boundary."""
    completed = _run_child(
        [
            sys.executable,
            "-m",
            "tests.performance.structural_probe",
            execution.CHILD_RUN_FLAG,
            execution.SOURCE_FLAG,
            str(MARKDOWN_PATH),
            f"{execution.TEXT_FLAG}={execution.STDIN_TEXT_SENTINEL}",
            "--syntax",
            model.Syntax.MARKDOWN.value,
        ],
        source=source,
    )

    payload = json.loads(completed.stdout)
    assert_with_context(
        isinstance(payload["duration_ns"], int) and payload["duration_ns"] >= 0,
        f"expected a non-negative integer duration_ns, got {payload['duration_ns']!r}",
    )


@pytest.mark.parametrize(
    ("source", "child_env"),
    [
        ("café — naïve", {"PYTHONIOENCODING": "latin-1"}),
        ("before\x00after", {}),
        ("x" * 200_000, {}),
        ("line\r\nline\n", {}),
    ],
    ids=["non-ascii-latin1-stream", "embedded-nul", "large", "crlf"],
)
def test_child_run_records_the_exact_text_under_differing_stream_encodings(
    source: str,
    child_env: dict[str, str],
) -> None:
    """Decode stdin as UTF-8 even when the child's stream encoding differs."""
    completed = _run_child(
        [
            sys.executable,
            "-c",
            _CHILD_RECORDER,
            "--child-run",
            "--source",
            "x",
            "--text=-",
            "--syntax",
            "rust_doc_comment",
        ],
        source=source,
        child_env=child_env,
    )

    stdout = completed.stdout.decode("utf-8")
    recorded_lines = [
        line for line in stdout.splitlines() if line.startswith("RECORDED=")
    ]
    assert recorded_lines, f"expected the recorder output; got {stdout!r}"
    recorded = json.loads(recorded_lines[-1].removeprefix("RECORDED="))
    assert_with_context(
        recorded == [[source, model.Syntax.RUST_DOC_COMMENT.value]],
        f"expected the exact text and syntax, got {recorded!r}",
    )


def test_default_runner_preserves_the_source_bytes() -> None:
    """Write stdin as bytes so platform newline translation cannot alter it."""
    child = textwrap.dedent(
        """\
        import sys
        sys.stdout.buffer.write(sys.stdin.buffer.read().hex().encode('ascii'))
        """,
    )
    source = "line\r\nline\n"

    completed = child_process.run_child_process(
        [sys.executable, "-c", child],
        cwd=REPOSITORY_ROOT,
        input=source,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )

    assert_with_context(
        completed.stdout == source.encode("utf-8").hex(),
        f"expected the source bytes unchanged, got {completed.stdout!r}",
    )


def test_parent_built_argv_reaches_the_child_with_a_non_markdown_syntax() -> None:
    """Carry the parent's syntax choice into a real child process."""
    source = "/// Synthetic Rust doc comment\nfn example() {}\n"
    request = boundary.ProbeRequest(
        path=boundary.repository_root() / boundary.RUST_FIXTURE,
        source=source,
        syntax=model.Syntax.RUST_DOC_COMMENT,
        byte_count=len(source.encode()),
    )
    argv = execution._child_command(request)
    child_args = argv[argv.index(execution.CHILD_RUN_FLAG) :]

    completed = _run_child(
        [sys.executable, "-c", _CHILD_RECORDER, *child_args],
        source=source,
    )

    stdout = completed.stdout.decode("utf-8")
    recorded_lines = [
        line for line in stdout.splitlines() if line.startswith("RECORDED=")
    ]
    assert recorded_lines, f"expected the recorder output; got {stdout!r}"
    recorded = json.loads(recorded_lines[-1].removeprefix("RECORDED="))
    assert_with_context(
        recorded == [[source, model.Syntax.RUST_DOC_COMMENT.value]],
        f"expected the parent's syntax in the child, got {recorded!r}",
    )
