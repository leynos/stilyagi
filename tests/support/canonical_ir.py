"""Read the native extraction payload for canonical IR contract tests."""

import json
import typing as typ

from stilyagi import _stilyagi_rs

if typ.TYPE_CHECKING:
    from tests.support.ir_identity import JSONType


def canonical_ir(source: str, syntax: str) -> dict[str, JSONType]:
    """Read the complete IR independently of the Python model projection.

    Parameters
    ----------
    source
        Source text to extract.
    syntax
        Syntax identifier accepted by the native extractor.

    Returns
    -------
    dict[str, JSONType]
        The JSON object produced by the bridge.

    Raises
    ------
    TypeError
        If the bridge omits canonical IR or its JSON root is not an object.

    Examples
    --------
    >>> canonical_ir("# Title", "markdown")["regions"] != []
    True
    """
    ir_json = _stilyagi_rs.extract_document(source, syntax).get("ir_json")
    if ir_json is None:
        msg = f"Expected canonical IR for {syntax}"
        raise TypeError(msg)
    parsed = json.loads(ir_json)
    if not isinstance(parsed, dict):
        msg = "Expected a JSON object at the root of canonical IR"
        raise TypeError(msg)
    return typ.cast("dict[str, JSONType]", parsed)
