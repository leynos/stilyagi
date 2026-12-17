//! BDD coverage for caller-supplied source identity across the `PyO3` bridge.
//!
//! The scenarios drive the registered module rather than the private
//! `extract_document_py` helper. The helper is what the module registers, so a
//! call to it proves the extraction path and says nothing about whether
//! `extract_document` was actually exposed under that name with that argument
//! shape. Building the module and calling the attribute is what a Python caller
//! does, so it is what the scenarios check.

use pyo3::{
    prelude::{Py, PyModule, Python},
    types::{PyAnyMethods, PyDict, PyTuple},
};
use rstest::fixture;
use rstest_bdd_macros::{given, scenario, then, when};
use serde_json::Value;

use crate::tests::payload::dict_item;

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
/// passing through a private helper that happens to exist.
fn call_export(module_name: &str, export: &str, args: &[&str]) -> Py<PyDict> {
    Python::attach(|py| {
        let arguments = PyTuple::new(py, args).expect("expected bridge argument tuple");
        let module =
            PyModule::new(py, module_name).expect("expected a constructible bridge module");
        crate::stilyagi_rs_module(py, &module).expect("expected the bridge module to register");
        module
            .getattr(export)
            .unwrap_or_else(|_| panic!("expected the registered {export} export"))
            .call1(arguments)
            .expect("expected the bridge call to succeed")
            .cast_into::<PyDict>()
            .expect("expected the bridge payload to be a dict")
            .unbind()
    })
}

/// Return the canonical IR the stored payload carries, parsed as JSON.
fn canonical_ir(state: &BridgeIdentityState) -> Value {
    let extracted_document = state
        .extracted_document
        .as_ref()
        .expect("expected an extracted bridge document");
    let ir_json = Python::attach(|py| {
        dict_item(extracted_document.bind(py), "ir_json")
            .expect("expected canonical IR")
            .extract::<String>()
            .expect("expected canonical IR JSON string")
    });
    serde_json::from_str(&ir_json).expect("expected valid canonical IR")
}

/// Return the `document` object from parsed canonical IR.
fn ir_document(ir: &Value) -> &Value {
    ir.get("document")
        .expect("expected document metadata in canonical IR")
}

#[given("the bridge identity fixture is ready")]
fn bridge_identity_fixture_is_ready() {}

#[when("the bridge extracts Markdown with a reported source path")]
fn bridge_extracts_markdown_with_a_reported_source_path(
    bridge_identity_state: &mut BridgeIdentityState,
) {
    bridge_identity_state.extracted_document = Some(call_export(
        "_stilyagi_rs_identity_bdd",
        "extract_document",
        &["# Heading", "markdown", "docs/guide.mdc"],
    ));
}

#[then("canonical IR retains the reported path and has no URI")]
fn canonical_ir_retains_the_reported_path_and_has_no_uri(
    bridge_identity_state: &BridgeIdentityState,
) {
    let ir = canonical_ir(bridge_identity_state);
    let document = ir_document(&ir);

    assert_eq!(
        document.get("path").and_then(Value::as_str),
        Some("docs/guide.mdc"),
        "expected the caller's path in canonical IR"
    );
    assert!(
        document.get("uri").is_some_and(Value::is_null),
        "expected no URI on the path-only native export"
    );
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
fn bridge_extracts_markdown_with_a_path_and_uri(bridge_identity_state: &mut BridgeIdentityState) {
    bridge_identity_state.extracted_document = Some(call_export(
        "_stilyagi_rs_identity_export_bdd",
        "extract_document_with_source_identity",
        &[
            "# Heading",
            "markdown",
            "docs/guide.md",
            "urn:stilyagi:guide",
        ],
    ));
}

#[then("canonical IR retains both identity components")]
fn canonical_ir_retains_both_identity_components(bridge_identity_state: &BridgeIdentityState) {
    let ir = canonical_ir(bridge_identity_state);
    let document = ir_document(&ir);

    assert_eq!(
        document.get("path").and_then(Value::as_str),
        Some("docs/guide.md"),
        "expected the caller's path in canonical IR"
    );
    assert_eq!(
        document.get("uri").and_then(Value::as_str),
        Some("urn:stilyagi:guide"),
        "expected the caller's URI in canonical IR"
    );
}

#[scenario(
    path = "tests/features/bridge_structure.feature",
    name = "Bridge registers the identity-complete extraction export"
)]
fn bridge_registers_the_identity_complete_extraction_export(
    #[from(bridge_identity_state)] _bridge_identity_state: BridgeIdentityState,
) {
}
