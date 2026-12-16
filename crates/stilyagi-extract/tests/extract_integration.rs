//! Integration tests for `stilyagi-extract`.

#[path = "extract/extraction_behaviour.rs"]
mod extraction_behaviour;
#[path = "extract/fixture_path_validation.rs"]
mod fixture_path_validation;
#[path = "extract/hydration.rs"]
mod hydration;
#[path = "extract/ir_identity.rs"]
mod ir_identity;
#[path = "extract/ir_snapshots.rs"]
mod ir_snapshots;
#[path = "extract/markdown_frontmatter_bdd.rs"]
mod markdown_frontmatter_bdd;
#[path = "extract/markdown_suppression_bdd.rs"]
mod markdown_suppression_bdd;
#[path = "extract/python_docstring_bdd.rs"]
mod python_docstring_bdd;
#[path = "extract/region_vocabulary.rs"]
mod region_vocabulary;
#[path = "extract/rust_doc_comment_bdd.rs"]
mod rust_doc_comment_bdd;
// The driver invokes `make` and takes a POSIX advisory lock, so it only has a
// meaning on a Unix host.
#[cfg(unix)]
#[path = "extract/snapshot_update_e2e.rs"]
mod snapshot_update_e2e;
#[path = "extract/snapshot_workflow.rs"]
mod snapshot_workflow;
#[path = "extract/spelling_display.rs"]
mod spelling_display;

#[path = "extract/test_utils.rs"]
mod test_utils;
