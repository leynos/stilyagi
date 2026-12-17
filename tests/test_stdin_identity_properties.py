"""Property coverage for standard-input reporting and IR identity.

The fixed CLI tests name the three origins a check input can have: a
discovered file, a named stream, and an unnamed stream. These properties cover
the stream boundary over arbitrary `--stdin-filename` spellings, including
empty, separator-bearing, and placeholder-spelled names. They state that the
supplied-name flag, the reporting label, and the persisted IR identity all
follow whether a name was supplied, and that an unnamed stream never persists
the `<stdin>` diagnostic placeholder.
"""

import io
import pathlib
import sys
import typing as typ
from unittest import mock

from hypothesis import given, settings
from hypothesis import strategies as st
from stilyagi import cli_io, model

_NAME: typ.Final[st.SearchStrategy[str | None]] = st.one_of(
    st.none(),
    st.text(max_size=24),
    st.sampled_from(("", "<stdin>", "notes.md", "docs/notes.md", "a/../b.md")),
)


@settings(max_examples=60, deadline=None)
@given(name=_NAME)
def test_stdin_name_mapping_follows_whether_a_name_was_supplied(
    name: str | None,
) -> None:
    """Map a generated name to the flag, reporting label, and IR identity."""
    with mock.patch.object(sys, "stdin", io.StringIO("# Notes\n")):
        stream = cli_io.stdin_check_input(name, model.Syntax.MARKDOWN)
    sourced = cli_io.read_source(stream)
    supplied = bool(name)
    expected_reported = (
        pathlib.Path(name).as_posix() if supplied else cli_io.STDIN_PLACEHOLDER
    )

    assert stream.stream_has_name is supplied, (
        "expected stream_has_name to match whether a name was supplied"
    )
    assert sourced.stream_has_name is supplied, (
        "expected the read boundary to preserve stream_has_name"
    )
    assert sourced.reported_path == expected_reported, (
        "expected reported_path to be the supplied POSIX name or placeholder"
    )
    if supplied:
        assert sourced.ir_source_path == expected_reported, (
            "expected a supplied name to reach IR identity verbatim"
        )
    else:
        assert sourced.ir_source_path is None, (
            "expected STDIN_PLACEHOLDER never to reach persisted IR identity"
        )
