"""Named tests for the supplied-name flag on standard-input identity mapping.

The property module states the mapping over arbitrary names. These named tests
pin the specific case that distinguishes the two readings: a user-supplied
``--stdin-filename <stdin>`` is indistinguishable by spelling from the unnamed
placeholder, so the IR identity decision must read `stream_has_name` rather
than compare the reported path against `STDIN_PLACEHOLDER`. Neither CLI command
accepts that suffix-less filename today (the stream is skipped or rejected
before extraction), so the regression is pinned at the boundary the CLI
delegates to.
"""

import io
import pathlib
import sys
import typing as typ

from stilyagi import check_execution, cli, cli_io, engine, model

from tests.support.check_pipeline_fixtures import (
    recording_reporter,
    run_for,
    silent_runner,
)

if typ.TYPE_CHECKING:
    import pytest


class _UnexpectedExtractionError(AssertionError):
    """Fail if a skipped stream reaches extraction."""

    def __init__(self) -> None:
        """Build the failure with its message inside the class."""
        super().__init__("the skipped stream must not reach extraction")


def test_stdin_check_input_records_a_supplied_placeholder_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A supplied `<stdin>` name sets the flag; an absent filename clears it."""
    monkeypatch.setattr(sys, "stdin", io.StringIO("# Notes\n"))
    named = cli_io.read_source(
        cli_io.stdin_check_input(cli_io.STDIN_PLACEHOLDER, model.Syntax.MARKDOWN)
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO("# Notes\n"))
    unnamed = cli_io.read_source(cli_io.stdin_check_input(None, model.Syntax.MARKDOWN))

    assert named.stream_has_name, "expected a supplied name to set the flag"
    assert named.reported_path == cli_io.STDIN_PLACEHOLDER, (
        "expected the supplied spelling to be reported verbatim"
    )
    assert named.ir_source_path == cli_io.STDIN_PLACEHOLDER, (
        "expected a supplied placeholder-spelled name to reach IR identity"
    )
    assert not unnamed.stream_has_name, (
        "expected an absent filename to clear the supplied-name flag"
    )
    assert unnamed.ir_source_path is None, (
        "expected an unnamed stream to record no IR identity"
    )


def test_ir_source_path_follows_the_supplied_name_flag() -> None:
    """The property reads the flag, not the placeholder spelling."""
    named_placeholder = cli_io.SourcedInput(
        reported_path=cli_io.STDIN_PLACEHOLDER,
        resolved_path=pathlib.Path(cli_io.STDIN_PLACEHOLDER),
        syntax=model.Syntax.MARKDOWN,
        source_bytes=b"# Notes\n",
        source_text="# Notes\n",
        from_stdin=True,
        stream_has_name=True,
    )
    unnamed_placeholder = cli_io.SourcedInput(
        reported_path=cli_io.STDIN_PLACEHOLDER,
        resolved_path=pathlib.Path(cli_io.STDIN_PLACEHOLDER),
        syntax=model.Syntax.MARKDOWN,
        source_bytes=b"# Notes\n",
        source_text="# Notes\n",
        from_stdin=True,
        stream_has_name=False,
    )

    assert named_placeholder.ir_source_path == cli_io.STDIN_PLACEHOLDER, (
        "expected a supplied placeholder-spelled name to be kept"
    )
    assert unnamed_placeholder.ir_source_path is None, (
        "expected an unnamed stream to record absent IR identity"
    )


def test_a_placeholder_spelled_name_reaches_extraction_identity(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The supplied-name flag, not the spelling, carries the name to IR."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "stdin", io.StringIO("# Notes\n"))
    captured: list[str | None] = []
    original = engine.extract_document

    def capture(
        text: str,
        syntax: model.Syntax,
        *,
        path: str | None = None,
        uri: str | None = None,
    ) -> model.Document:
        """Record the identity the check pipeline supplies to extraction."""
        captured.append(path)
        return original(text, syntax, path=path, uri=uri)

    monkeypatch.setattr(engine, "extract_document", capture)
    failures, report = recording_reporter()
    stream = cli_io.stdin_check_input(cli_io.STDIN_PLACEHOLDER, model.Syntax.MARKDOWN)

    result = check_execution.check_one_file(
        stream,
        run_for(silent_runner, report),
    )

    assert not result.had_error, f"expected no failure; reported {failures!r}"
    assert captured == [cli_io.STDIN_PLACEHOLDER], (
        "expected a supplied placeholder-spelled name to reach extraction"
    )


def test_cli_skips_a_placeholder_spelled_stdin_filename_before_extraction(
    tmp_path: pathlib.Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Pin the observation behind D10: the CLI never reaches this predicate.

    The stream's syntax is selected from the filename's final suffix, and
    ``<stdin>`` has no registered extractor, so `check` skips the stream with a
    warning instead of extracting it. If the suffix rule ever changes to admit
    the placeholder spelling, this test fails and the CLI-level capture test
    becomes possible.
    """
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "stdin", io.StringIO("# Notes\n"))

    def unexpected_extraction(*_args: object, **_kwargs: object) -> object:
        """Fail if the skipped stream reaches extraction."""
        raise _UnexpectedExtractionError

    monkeypatch.setattr(engine, "extract_document_result", unexpected_extraction)

    assert (
        cli.main(["check", "-", "--stdin-filename", cli_io.STDIN_PLACEHOLDER]) == 0
    ), "expected a skipped stream to exit cleanly"
    captured = capsys.readouterr()
    assert "skipping stdin without a registered extractor: <stdin>" in (
        captured.out + captured.err
    ), "expected the skip warning to name the placeholder-spelled filename"
    assert "checked 0 files (1 skipped" in captured.out, (
        "expected the run summary to count the skipped stream"
    )
