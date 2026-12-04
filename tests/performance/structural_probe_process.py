"""Production child-process adapter for the structural probe's cold runs.

The cold path sends source text on standard input. Text-mode ``subprocess``
translation rewrites newlines on Windows, so this adapter writes UTF-8 bytes to
a binary pipe and decodes the captured output back to text for the
subprocess-runner port. Keeping the adapter here leaves the boundary module to
own the port declarations and their production defaults.
"""

import dataclasses as dc
import subprocess  # ruff: ignore[suspicious-subprocess-import] -- justified: the production adapter for the injectable runner
import typing as typ

if typ.TYPE_CHECKING:
    import collections.abc as cabc
    import pathlib


@dc.dataclass(frozen=True, slots=True)
class _ChildOptions:
    """The subprocess options the cold-runner port supplies.

    Parameters
    ----------
    cwd:
        Working directory for the child.
    input_text:
        Source text to encode as UTF-8 bytes on standard input.
    check:
        Whether a non-zero child exit raises.
    capture_output:
        Whether to capture the child's standard streams.
    encoding:
        Encoding for the source bytes and the decoded output.

    Examples
    --------
    >>> options = _ChildOptions.from_options(
    ...     {
    ...         "cwd": ".",
    ...         "input": "text",
    ...         "check": True,
    ...         "capture_output": True,
    ...         "text": True,
    ...         "encoding": "utf-8",
    ...     }
    ... )
    >>> options.input_text
    'text'
    """

    cwd: str | pathlib.Path
    input_text: str
    check: bool
    capture_output: bool
    encoding: str

    @classmethod
    def from_options(cls, options: dict[str, object]) -> _ChildOptions:
        """Consume the port's run options from a keyword mapping."""
        cwd = typ.cast("str | pathlib.Path", options.pop("cwd"))
        input_text = typ.cast("str", options.pop("input"))
        check = typ.cast("bool", options.pop("check"))
        capture_output = typ.cast("bool", options.pop("capture_output"))
        encoding = str(options.pop("encoding", "utf-8"))
        options.pop("text", None)
        options.pop("universal_newlines", None)
        options.pop("errors", None)
        return cls(
            cwd=cwd,
            input_text=input_text,
            check=check,
            capture_output=capture_output,
            encoding=encoding,
        )


def _text_result(
    completed: subprocess.CompletedProcess[bytes],
    encoding: str,
) -> subprocess.CompletedProcess[str]:
    """Decode a binary child result into the runner port's text shape."""
    stdout = (
        ""
        if completed.stdout is None
        else completed.stdout.decode(encoding, errors="replace")
    )
    stderr = (
        ""
        if completed.stderr is None
        else completed.stderr.decode(encoding, errors="replace")
    )
    return subprocess.CompletedProcess(
        completed.args,
        completed.returncode,
        stdout=stdout,
        stderr=stderr,
    )


def run_child_process(
    argv: cabc.Sequence[str],
    **options: object,
) -> subprocess.CompletedProcess[str]:
    r"""Run the cold child with UTF-8 bytes on stdin and decoded text output.

    ``subprocess.run(..., text=True)`` translates ``\n`` to the platform line
    separator while writing stdin, so on Windows an existing ``\r\n`` would
    arrive as ``\r\r\n``. Writing UTF-8 bytes to a binary pipe preserves the
    source exactly. The caller's ``text``, ``encoding``, ``errors``, and
    ``universal_newlines`` options are consumed here rather than forwarded;
    other options the runner port supplies are not needed by this adapter.

    Parameters
    ----------
    argv:
        The child command, built by the probe's own cold protocol.
    **options:
        The subprocess options the runner port supplies: ``cwd``, ``input``,
        ``check``, and ``capture_output``.

    Returns
    -------
    subprocess.CompletedProcess[str]
        The completed child, with standard output and error decoded as UTF-8.

    Raises
    ------
    subprocess.CalledProcessError
        ``check`` was true and the child exited non-zero.

    Examples
    --------
    >>> import sys
    >>> run_child_process(
    ...     [sys.executable, "-c", "print('ok')"],
    ...     cwd=".",
    ...     input="",
    ...     check=True,
    ...     capture_output=True,
    ...     text=True,
    ... ).stdout.strip()
    'ok'
    """
    parsed = _ChildOptions.from_options(options)
    completed = subprocess.run(  # ruff: ignore[subprocess-without-shell-equals-true] -- justified: fixed argv from the probe's own cold protocol; no shell
        argv,
        cwd=parsed.cwd,
        input=parsed.input_text.encode(parsed.encoding),
        check=False,
        capture_output=parsed.capture_output,
    )
    result = _text_result(completed, parsed.encoding)
    if parsed.check and result.returncode != 0:
        raise subprocess.CalledProcessError(
            result.returncode,
            result.args,
            output=result.stdout,
            stderr=result.stderr,
        )
    return result
