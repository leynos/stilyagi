//! Source identity contracts across the `PyO3` extraction boundary.
//!
//! Two native exports exist. `extract_document` keeps its original
//! two-or-three positional shape for callers that only have text and possibly
//! a path. `extract_document_with_source_identity` takes all four positions so
//! both identity components are expressible. These tests pin the recorded
//! values, the argument contract, and the error mapping for both.

use proptest::prelude::*;
use pyo3::{
    exceptions::{PyTypeError, PyValueError},
    prelude::{IntoPyObject, Py, PyAnyMethods, PyResult, Python},
    types::{PyDict, PyDictMethods, PyTuple},
};
use rstest::rstest;
use serde_json::Value;

use super::{
    BridgeExtractRequest,
    bridge_extract_document,
    extract_document_py,
    extract_document_with_source_identity_function,
    extract_document_with_source_identity_py,
};
use crate::check_metrics::with_metrics_test_lock;

/// A full identity request for the four-argument native export.
struct BridgeIdentityRequest<'a> {
    source: &'a str,
    syntax: &'a str,
    path: Option<&'a str>,
    uri: Option<&'a str>,
}

/// Extract through the identity-complete native export with Python attached.
fn bridge_extract_document_with_identity(
    request: &BridgeIdentityRequest<'_>,
) -> PyResult<Py<PyDict>> {
    with_metrics_test_lock(|| {
        Python::attach(|py| {
            // Every position is `Option<&str>` so an absent identity component
            // reaches the bridge as the Python `None` it must accept.
            let args = PyTuple::new(
                py,
                [
                    Some(request.source),
                    Some(request.syntax),
                    request.path,
                    request.uri,
                ],
            )?;
            extract_document_with_source_identity_py(py, &args)
        })
    })
}

#[rstest]
#[case("docs/guide.md")]
#[case("nested/frontmatter.mdc")]
fn bridge_preserves_reported_path_and_leaves_uri_absent(#[case] path: &str) {
    let payload = bridge_extract_document(&BridgeExtractRequest {
        source: "# Heading",
        syntax: "markdown",
        source_path: Some(path),
    })
    .expect("expected the bridge to extract Markdown with an identity");
    let ir = canonical_ir_json(&payload).expect("expected canonical IR JSON");
    let document = document_metadata(&ir).expect("expected document metadata");

    assert_eq!(
        document.get("path").and_then(Value::as_str),
        Some(path),
        "the bridge must record the reported path verbatim"
    );
    assert!(
        document.get("uri").is_some_and(Value::is_null),
        "the path-only native export must leave the URI null"
    );
}

#[rstest]
fn bridge_keeps_two_argument_calls_anonymous() {
    let payload = bridge_extract_document(&BridgeExtractRequest {
        source: "# Heading",
        syntax: "markdown",
        source_path: None,
    })
    .expect("expected the legacy bridge call shape to keep working");
    let ir = canonical_ir_json(&payload).expect("expected canonical IR JSON");
    let document = document_metadata(&ir).expect("expected document metadata");

    assert!(
        document.get("path").is_some_and(Value::is_null),
        "a two-argument call must record an anonymous path"
    );
    assert!(
        document.get("uri").is_some_and(Value::is_null),
        "a two-argument call must record an anonymous URI"
    );
}

#[rstest]
fn bridge_accepts_explicit_none_as_anonymous_identity() {
    let payload = with_metrics_test_lock(|| {
        Python::attach(|py| {
            let args = PyTuple::new(py, [Some("# Heading"), Some("markdown"), None::<&str>])?;
            extract_document_py(py, &args)
        })
    })
    .expect("expected an explicit None source path to preserve anonymous identity");
    let ir = canonical_ir_json(&payload).expect("expected canonical IR JSON");
    let document = document_metadata(&ir).expect("expected document metadata");

    assert!(
        document.get("path").is_some_and(Value::is_null),
        "an explicit None path must record an anonymous path"
    );
    assert!(
        document.get("uri").is_some_and(Value::is_null),
        "the path-only export must record an anonymous URI"
    );
}

#[rstest]
#[case::both(Some("docs/guide.md"), Some("urn:stilyagi:guide"))]
#[case::path_only(Some("docs/guide.md"), None)]
#[case::uri_only(None, Some("urn:stilyagi:guide"))]
#[case::neither(None, None)]
fn identity_export_records_the_supplied_components(
    #[case] path: Option<&str>,
    #[case] uri: Option<&str>,
) {
    let payload = bridge_extract_document_with_identity(&BridgeIdentityRequest {
        source: "# Heading",
        syntax: "markdown",
        path,
        uri,
    })
    .expect("expected identity-aware extraction to succeed");
    let ir = canonical_ir_json(&payload).expect("expected canonical IR JSON");
    let document = document_metadata(&ir).expect("expected document metadata");

    assert_eq!(
        document.get("path").and_then(Value::as_str),
        path,
        "the identity export must record the supplied path verbatim"
    );
    assert_eq!(
        document.get("uri").and_then(Value::as_str),
        uri,
        "the identity export must record the supplied URI verbatim"
    );
}

#[rstest]
fn identity_export_does_not_change_the_content_hash() {
    let anonymous = bridge_extract_document_with_identity(&BridgeIdentityRequest {
        source: "# Heading",
        syntax: "markdown",
        path: None,
        uri: None,
    })
    .expect("expected anonymous extraction to succeed");
    let identified = bridge_extract_document_with_identity(&BridgeIdentityRequest {
        source: "# Heading",
        syntax: "markdown",
        path: Some("docs/guide.md"),
        uri: Some("urn:stilyagi:guide"),
    })
    .expect("expected identified extraction to succeed");

    assert_eq!(
        content_hash(&anonymous).expect("expected a content hash"),
        content_hash(&identified).expect("expected a content hash"),
        "identity must not participate in the content hash"
    );
}

#[rstest]
fn identity_export_rejects_unexpected_kwargs() {
    let error = with_metrics_test_lock(|| {
        Python::attach(|py| {
            let function = extract_document_with_source_identity_function(py)?;
            let args = PyTuple::new(py, ["# Heading", "markdown", "docs/guide.md", "urn:x"])?;
            let kwargs = PyDict::new(py);
            kwargs.set_item("unexpected", true)?;
            function.call(args, Some(&kwargs)).map(|_| ())
        })
    })
    .expect_err("expected unexpected keyword arguments to be rejected");
    assert!(
        is_type_error(&error),
        "unexpected keyword arguments must raise TypeError, got {error:?}"
    );
}

#[rstest]
#[case::too_few(3)]
#[case::too_many(5)]
fn identity_export_rejects_other_argument_counts(#[case] arity: usize) {
    let error = arity_rejection(arity).expect("expected the call to be rejected");
    assert!(
        is_type_error(&error),
        "an arity of {arity} must raise TypeError, got {error:?}"
    );
    assert!(
        error.to_string().contains("expected 4 arguments"),
        "the arity error must state the expected count: {error}"
    );
}

#[rstest]
fn identity_export_rejects_non_string_identity() {
    let error = with_metrics_test_lock(|| {
        Python::attach(|py| {
            // The URI is a Python int rather than a string. A bridge that
            // stringified it would accept a nonsense identity, so the
            // extraction of `Option<String>` must reject it.
            let args = PyTuple::new(
                py,
                [
                    "# Heading".into_pyobject(py)?.into_any(),
                    "markdown".into_pyobject(py)?.into_any(),
                    "docs/guide.md".into_pyobject(py)?.into_any(),
                    7i64.into_pyobject(py)?.into_any(),
                ],
            )?;
            extract_document_with_source_identity_py(py, &args).map(|_| ())
        })
    })
    .expect_err("expected a non-string URI to be rejected");
    assert!(
        is_type_error(&error),
        "a non-string identity component must raise TypeError, got {error:?}"
    );
}

#[rstest]
fn identity_export_preserves_invalid_syntax_error_mapping() {
    let error = bridge_extract_document_with_identity(&BridgeIdentityRequest {
        source: "# Heading",
        syntax: "not_a_syntax",
        path: None,
        uri: None,
    })
    .expect_err("expected an unknown syntax to be rejected");
    Python::attach(|py| {
        assert!(
            error.is_instance_of::<PyValueError>(py),
            "an unknown syntax must still surface as ValueError, got {error:?}"
        );
    });
    assert!(
        error.to_string().contains("not_a_syntax"),
        "the rejected syntax name must appear in the error display: {error}"
    );
}

/// Generate an optional identity component biased toward awkward spellings.
fn identity_component() -> impl Strategy<Value = Option<String>> {
    let fixed = prop_oneof![
        Just(None),
        Just(Some(String::new())),
        Just(Some("..".to_owned())),
        Just(Some("docs\\guide.md".to_owned())),
        Just(Some("café/文档.md".to_owned())),
        Just(Some("file:///repo/docs/guide.md".to_owned())),
        Just(Some("urn:stilyagi:guide".to_owned())),
        Just(Some("<stdin>".to_owned())),
    ];
    prop_oneof![
        fixed,
        prop::collection::vec(any::<char>(), 0..24)
            .prop_map(|chars| Some(chars.into_iter().collect::<String>())),
    ]
}

proptest! {
    #[test]
    fn identity_export_records_generated_components_verbatim(
        path in identity_component(),
        uri in identity_component(),
    ) {
        let payload = bridge_extract_document_with_identity(&BridgeIdentityRequest {
            source: "# Heading",
            syntax: "markdown",
            path: path.as_deref(),
            uri: uri.as_deref(),
        })
        .expect("generated identity should extract through the bridge");
        let ir = canonical_ir_json(&payload).expect("expected canonical IR JSON");
        let document = document_metadata(&ir).expect("expected document metadata");

        prop_assert_eq!(
            document.get("path").and_then(Value::as_str),
            path.as_deref()
        );
        prop_assert_eq!(
            document.get("uri").and_then(Value::as_str),
            uri.as_deref()
        );

        let anonymous = bridge_extract_document_with_identity(&BridgeIdentityRequest {
            source: "# Heading",
            syntax: "markdown",
            path: None,
            uri: None,
        })
        .expect("anonymous extraction should succeed through the bridge");
        prop_assert_eq!(
            content_hash(&payload).expect("expected a content hash"),
            content_hash(&anonymous).expect("expected a content hash")
        );
    }
}

/// Call the identity export with `arity` arguments and return its rejection.
///
/// A count other than four must be refused; the caller asserts the error's
/// type and message, so this helper only performs the fallible setup.
fn arity_rejection(arity: usize) -> Result<pyo3::PyErr, Box<dyn std::error::Error>> {
    let items = ["# Heading", "markdown", "docs/guide.md", "urn:x", "extra"];
    let head = items
        .get(..arity)
        .ok_or("the arity cases stay within the argument table")?;
    let rejected = with_metrics_test_lock(|| {
        Python::attach(|py| {
            let args = PyTuple::new(py, head)?;
            extract_document_with_source_identity_py(py, &args).map(|_| ())
        })
    });
    rejected
        .err()
        .ok_or_else(|| "the identity export must reject an argument count other than four".into())
}

fn is_type_error(error: &pyo3::PyErr) -> bool {
    Python::attach(|py| error.is_instance_of::<PyTypeError>(py))
}

fn content_hash(payload: &Py<PyDict>) -> Result<String, Box<dyn std::error::Error>> {
    let ir = canonical_ir_json(payload)?;
    let hash = document_metadata(&ir)?
        .get("content_hash")
        .and_then(Value::as_str)
        .ok_or("canonical IR document must carry a string content_hash")?;
    Ok(hash.to_owned())
}

fn document_metadata(ir: &Value) -> Result<&Value, Box<dyn std::error::Error>> {
    ir.get("document")
        .ok_or_else(|| "canonical IR must carry a document object".into())
}

fn canonical_ir_json(payload: &Py<PyDict>) -> Result<Value, Box<dyn std::error::Error>> {
    let ir_json = Python::attach(|py| {
        payload
            .bind(py)
            .get_item("ir_json")?
            .ok_or_else(|| pyo3::exceptions::PyKeyError::new_err("ir_json"))?
            .extract::<String>()
    })?;
    Ok(serde_json::from_str(&ir_json)?)
}
