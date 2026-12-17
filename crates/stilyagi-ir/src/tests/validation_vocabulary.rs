//! Format and schema-version vocabulary tests for the shared validator.
//!
//! `SourceFormat` and `is_compatible_schema_version` are the reader-facing half
//! of the envelope contract: the format catalogue, its stable spellings, and
//! RFC 0001 §9's major-only rule. They live apart from the mutation table so
//! each module stays inside the module-size limit.

use rstest::rstest;

use crate::{DocumentMetadata, validation::SourceFormat};

#[rstest]
fn source_formats_round_trip_through_stable_spellings() {
    let spellings = SourceFormat::ALL
        .iter()
        .map(|format| format.as_str())
        .collect::<Vec<_>>();

    assert_eq!(
        spellings,
        vec!["markdown", "python", "rust"],
        "the source-format catalogue must retain its stable spellings"
    );
    for format in SourceFormat::ALL {
        assert_eq!(
            SourceFormat::try_from(format.as_str()),
            Ok(*format),
            "every format must round-trip through its stable spelling"
        );
    }
}

#[rstest]
fn an_unknown_source_format_is_rejected() {
    let Err(error) = SourceFormat::try_from("scratch") else {
        panic!("an unknown format should be rejected");
    };

    assert_eq!(
        error.value(),
        "scratch",
        "the rejected spelling must be preserved for echoing back"
    );
}

#[rstest]
#[case("markdown", Some(SourceFormat::Markdown))]
#[case("python", Some(SourceFormat::Python))]
#[case("rust", Some(SourceFormat::Rust))]
#[case("scratch", None)]
fn document_metadata_exposes_its_source_format(
    #[case] syntax: &str,
    #[case] expected: Option<SourceFormat>,
) {
    let metadata = DocumentMetadata::new(syntax, None, None, "");

    assert_eq!(
        metadata.source_format(),
        expected,
        "metadata must expose the source format for {syntax:?}"
    );
}

#[rstest]
#[case("1.0.0", true)]
#[case("1.2.0", true)]
#[case("1.99.9", true)]
#[case("0.9.0", false)]
#[case("2.0.0", false)]
#[case("current", false)]
#[case::one_part("1", false)]
#[case::non_numeric_minor("1.x.0", false)]
#[case::too_many_parts("1.2.3.4", false)]
#[case::signed_major("+1.2.0", false)]
#[case::signed_minor("1.+2.0", false)]
#[case::build_metadata("1.2.0+build.1", true)]
#[case::prerelease("1.3.0-rc.1", true)]
#[case::other_major_prerelease("2.0.0-rc.1", false)]
#[case::empty_build("1.2.0+", false)]
#[case::empty_prerelease("1.2.0-", false)]
#[case::dotted_build("1.2.0+build.1.sha.abc", true)]
#[case::unbounded_minor("1.18446744073709551616.0", true)]
#[case::unbounded_patch("1.0.18446744073709551616", true)]
#[case::leading_zero_major("01.2.0", false)]
#[case::leading_zero_minor("1.02.0", false)]
#[case::leading_zero_patch("1.2.00", false)]
#[case::leading_zero_prerelease("1.2.0-01", false)]
#[case::prerelease_zero("1.2.0-0", true)]
#[case::build_leading_zero("1.2.0+01", true)]
#[case::numeric_identifier_in_sequence("1.2.0-rc.01", false)]
fn schema_version_compatibility_is_major_scoped(#[case] version: &str, #[case] expected: bool) {
    assert_eq!(
        crate::is_compatible_schema_version(version),
        expected,
        "compatibility for schema version {version:?} must be major-scoped"
    );
}
