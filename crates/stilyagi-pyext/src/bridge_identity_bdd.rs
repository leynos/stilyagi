//! BDD coverage for caller-supplied source identity across the `PyO3` bridge.
//!
//! The scenarios drive the registered module rather than the private
//! `extract_document_py` helper. The helper is what the module registers, so a
//! call to it proves the extraction path and says nothing about whether
//! `extract_document` was actually exposed under that name with that argument
//! shape. Building the module and calling the attribute is what a Python caller
//! does, so it is what the scenarios check.
//!
//! Every helper here is a setup or lookup step rather than a test body, so each
//! returns a `Result` and the step propagates it. `expect` is reserved for the
//! assertions the `then` steps make, which is the one place the repository's
//! guidance allows it.

use pyo3::{
    prelude::{Py, PyModule, PyResult, Python},
    types::{PyAnyMethods, PyDict, PyTuple},
};
use rstest::fixture;
use rstest_bdd_macros::{given, scenario, then, when};
use serde_json::Value;

use crate::tests::payload::dict_string;

/// The result of one bridge invocation, kept as the payload Python returned.
struct BridgeIdentityState {
    extracted_document: Option<Py<PyDict>>,
}

#[fixture]
fn bridge_identity_state() -> BridgeIdentityState {
    BridgeIdentityState {
        extracted_document: None,
    }
}

/// Call one registered export with the supplied positional arguments.
///
/// This builds the module and reads the attribute by name, which is the call a
/// Python caller makes: a missing or renamed export fails here rather than
/// passing through a private helper that happens to exist. A missing export
/// surfaces as the `AttributeError` `getattr` raises, whose message already
/// names the export.
fn call_export(module_name: &str, export: &str, args: &[&str]) -> PyResult<Py<PyDict>> {
    Python::attach(|py| {
        let arguments = PyTuple::new(py, args)?;
        let module = PyModule::new(py, module_name)?;
        crate::stilyagi_rs_module(py, &module)?;
        Ok(module
            .getattr(export)?
            .call1(arguments)?
            .cast_into::<PyDict>()?
            .unbind())
    })
}

/// Return the canonical IR the stored payload carries, parsed as JSON.
///
/// The document is retained as Rust's canonical JSON, so this parses it back
/// into a [`Value`]: the assertions then read the same bytes a Python caller
/// would, rather than a re-serialized view of the typed payload.
fn canonical_ir(state: &BridgeIdentityState) -> PyResult<Value> {
    let Some(extracted_document) = state.extracted_document.as_ref() else {
        return Err(pyo3::exceptions::PyValueError::new_err(
            "no bridge document has been extracted yet",
        ));
    };
    let ir_json = Python::attach(|py| dict_string(extracted_document.bind(py), "ir_json"))?;
    serde_json::from_str(&ir_json)
        .map_err(|error| pyo3::exceptions::PyValueError::new_err(error.to_string()))
}

/// Return the `document` object from parsed canonical IR.
fn ir_document(ir: &Value) -> PyResult<&Value> {
    ir.get("document").ok_or_else(|| {
        pyo3::exceptions::PyKeyError::new_err("canonical IR has no document metadata")
    })
}

/// Read one identity component from the `document` object.
///
/// A component is present as a string or as an explicit `null`, so absence of
/// the key is a contract failure rather than anonymous identity: a change such
/// as `skip_serializing_if` on the metadata would otherwise read as "no
/// identity" and both scenarios would still pass. A non-string value is refused
/// for the same reason.
fn identity_component(document: &Value, name: &str) -> PyResult<Option<String>> {
    match document.get(name) {
        Some(Value::String(value)) => Ok(Some(value.clone())),
        Some(Value::Null) => Ok(None),
        Some(other) => Err(pyo3::exceptions::PyValueError::new_err(format!(
            "canonical IR document.{name} must be a string or null, found {other}"
        ))),
        None => Err(pyo3::exceptions::PyKeyError::new_err(format!(
            "canonical IR document must carry a {name} key, even when it is null"
        ))),
    }
}

/// Read the `(path, uri)` identity pair from parsed canonical IR.
fn identity_pair(state: &BridgeIdentityState) -> PyResult<(Option<String>, Option<String>)> {
    let ir = canonical_ir(state)?;
    let document = ir_document(&ir)?;
    Ok((
        identity_component(document, "path")?,
        identity_component(document, "uri")?,
    ))
}

#[given("the bridge identity fixture is ready")]
fn bridge_identity_fixture_is_ready() {}

#[when("the bridge extracts Markdown with a reported source path")]
fn bridge_extracts_markdown_with_a_reported_source_path(
    bridge_identity_state: &mut BridgeIdentityState,
) -> PyResult<()> {
    bridge_identity_state.extracted_document = Some(call_export(
        "_stilyagi_rs_identity_bdd",
        "extract_document",
        &["# Heading", "markdown", "docs/guide.mdc"],
    )?);
    Ok(())
}

#[then("canonical IR retains the reported path and has no URI")]
fn canonical_ir_retains_the_reported_path_and_has_no_uri(
    bridge_identity_state: &BridgeIdentityState,
) -> PyResult<()> {
    let pair = identity_pair(bridge_identity_state)?;
    assert_eq!(
        pair,
        (Some("docs/guide.mdc".to_owned()), None),
        "the path-only export must record the path and leave the URI absent"
    );
    Ok(())
}

#[scenario(
    path = "tests/features/bridge_structure.feature",
    name = "Bridge reports the caller-supplied Markdown path in canonical IR"
)]
fn bridge_reports_the_caller_supplied_markdown_path(
    #[from(bridge_identity_state)] _bridge_identity_state: BridgeIdentityState,
) {
}

#[when("the bridge extracts Markdown with a path and URI")]
fn bridge_extracts_markdown_with_a_path_and_uri(
    bridge_identity_state: &mut BridgeIdentityState,
) -> PyResult<()> {
    bridge_identity_state.extracted_document = Some(call_export(
        "_stilyagi_rs_identity_export_bdd",
        "extract_document_with_source_identity",
        &[
            "# Heading",
            "markdown",
            "docs/guide.md",
            "urn:stilyagi:guide",
        ],
    )?);
    Ok(())
}

#[then("canonical IR retains both identity components")]
fn canonical_ir_retains_both_identity_components(
    bridge_identity_state: &BridgeIdentityState,
) -> PyResult<()> {
    let pair = identity_pair(bridge_identity_state)?;
    assert_eq!(
        pair,
        (
            Some("docs/guide.md".to_owned()),
            Some("urn:stilyagi:guide".to_owned())
        ),
        "the identity export must record both components verbatim"
    );
    Ok(())
}

#[scenario(
    path = "tests/features/bridge_structure.feature",
    name = "Bridge registers the identity-complete extraction export"
)]
fn bridge_registers_the_identity_complete_extraction_export(
    #[from(bridge_identity_state)] _bridge_identity_state: BridgeIdentityState,
) {
}
