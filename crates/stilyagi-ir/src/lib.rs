//! Intermediate representation (IR) domain types and shared helpers.
//!
//! The crate owns Stilyagi's stable, source-faithful IR vocabulary. Markdown
//! parsers, `PyO3` bridges, and Python models adapt to these types rather than
//! defining their own logical document contracts.

mod canonical_json;
mod diagnostics;
mod document;
mod region;
mod source_identity;
pub mod suppression;
mod tree;
pub mod validation;

pub use canonical_json::{content_hash_for, line_index_for};
pub use diagnostics::{IrError, IrSuppression, RangeRole, SuppressionKind};
pub use document::{DocumentMetadata, IrBuildContext, IrDocument, ProducerMetadata};
pub use region::{
    InvalidRegionKind,
    IrOwner,
    IrRegion,
    IrSegment,
    RegionKind,
    SegmentOrigin,
    SyntheticReason,
};
pub use source_identity::SourceIdentity;
pub use suppression::{
    AUTHORED_DIRECTIVE_ERROR_CODES,
    DirectiveError,
    DirectiveOutcome,
    DirectiveVerb,
    ParsedDirective,
    SuppressionCandidate,
    SuppressionValidationError,
    is_directive_marker,
    parse_comment_directive,
    suppressions_from_candidates,
    validate_suppressions,
    verb_kind,
};
pub use tree::{IrNode, IrTree, NodeFlags, SourceSpan};

/// Current schema version for Stilyagi IR documents.
///
/// Advanced from `1.1.0` when the envelope invariants became a shared,
/// producer-visible guarantee (ADR 0017). Compatibility follows RFC 0001 §9:
/// see [`is_compatible_schema_version`].
pub const SCHEMA_VERSION: &str = "1.2.0";

/// Return whether a reader at [`SCHEMA_VERSION`] may consume `candidate`.
///
/// RFC 0001 §9 requires consumers to reject an unknown *major* version and to
/// accept a document whose major matches, because optional fields are added
/// in minor versions and unknown fields are ignored within a major. RFC 0001
/// §4 defines `schema_version` as a semantic version string, so a pre-release
/// or build suffix does not change compatibility: `"1.2.0+build.1"` and
/// `"1.3.0-rc.1"` both have major 1. A string that is not a semantic version
/// is treated as incompatible rather than guessed at, so `"1"`, `"1.2.3.4"`,
/// and `"1.invalid"` are all rejected.
///
/// # Parameters
///
/// - `candidate`: the schema version string read from a document.
///
/// # Returns
///
/// `true` when `candidate` has the reader's major version, otherwise `false`.
///
/// # Examples
///
/// ```
/// use stilyagi_ir::is_compatible_schema_version;
///
/// assert!(
///     is_compatible_schema_version("1.0.0"),
///     "same major 1 is compatible"
/// );
/// assert!(
///     is_compatible_schema_version("1.9.3"),
///     "same major 1 is compatible"
/// );
/// assert!(
///     is_compatible_schema_version("1.2.0+build.1"),
///     "build metadata does not change the major"
/// );
/// assert!(
///     !is_compatible_schema_version("1.2.0+"),
///     "empty build metadata is not a semantic version"
/// );
/// assert!(
///     is_compatible_schema_version("1.3.0-rc.1"),
///     "a pre-release of the same major is compatible"
/// );
/// assert!(
///     !is_compatible_schema_version("2.0.0-rc.1"),
///     "a pre-release of another major is incompatible"
/// );
/// assert!(
///     is_compatible_schema_version("1.18446744073709551616.0"),
///     "SemVer sets no upper bound on a numeric component"
/// );
/// assert!(
///     !is_compatible_schema_version("01.2.0"),
///     "SemVer forbids a leading zero in a core component"
/// );
/// assert!(
///     !is_compatible_schema_version("1.2.0-01"),
///     "SemVer forbids a leading zero in a numeric pre-release identifier"
/// );
/// assert!(
///     !is_compatible_schema_version("0.9.0"),
///     "major 0 is incompatible"
/// );
/// assert!(
///     !is_compatible_schema_version("2.0.0"),
///     "major 2 is incompatible"
/// );
/// assert!(
///     !is_compatible_schema_version("current"),
///     "a non-version is rejected"
/// );
/// assert!(
///     !is_compatible_schema_version("1"),
///     "a one-part version is rejected"
/// );
/// assert!(
///     !is_compatible_schema_version("1.invalid"),
///     "a non-numeric component is rejected"
/// );
/// assert!(
///     !is_compatible_schema_version("+1.2.0"),
///     "a signed component is rejected"
/// );
/// ```
#[must_use]
pub fn is_compatible_schema_version(candidate: &str) -> bool {
    let reader_major = major_of(SCHEMA_VERSION);
    let candidate_major = major_of(candidate);
    matches!((reader_major, candidate_major), (Some(reader), Some(other)) if reader == other)
}

/// Return the major component of a semantic version string.
///
/// A semantic version is `major.minor.patch`, optionally followed by a
/// pre-release (`-rc.1`) and build metadata (`+build.1`). Only the major
/// decides compatibility, so the minor and patch are validated for form but
/// not converted to integers: `SemVer` 2.0.0 sets no upper bound on a numeric
/// component, and `1.18446744073709551616.0` is a valid same-major version. A
/// malformed version rejects the whole string, so an invalid version never
/// compares equal to a real major.
fn major_of(version: &str) -> Option<u64> {
    let (without_build, build) = split_suffix(version, '+');
    let (core, pre_release) = split_suffix(without_build, '-');
    if !build_is_valid(build) || !pre_release_is_valid(pre_release) {
        return None;
    }

    let mut parts = core.split('.');
    let major = parse_component(parts.next()?)?;
    if !is_numeric_component(parts.next()?) || !is_numeric_component(parts.next()?) {
        return None;
    }
    if parts.next().is_some() {
        return None;
    }
    Some(major)
}

/// Split `version` at the first `marker`, keeping an empty suffix distinct
/// from an absent one so the identifier check can reject `"1.2.0+"`.
fn split_suffix(version: &str, marker: char) -> (&str, Option<&str>) {
    version
        .split_once(marker)
        .map_or((version, None), |(prefix, suffix)| (prefix, Some(suffix)))
}

/// Whether a core component is digits with no leading zero.
///
/// `SemVer` 2.0.0 forbids leading zeroes except for the value `0` itself, so
/// `01.2.0` and `1.02.0` are not semantic versions. The numeric value is not
/// computed: only the major needs one, and an unbounded component would
/// overflow it.
fn is_numeric_component(component: &str) -> bool {
    !component.is_empty()
        && component.bytes().all(|byte| byte.is_ascii_digit())
        && (component == "0" || !component.starts_with('0'))
}

/// Whether optional build metadata is absent or a valid identifier sequence.
///
/// Build identifiers are ASCII alphanumerics and hyphens, and `SemVer` 2.0.0
/// permits leading zeroes here, so `1.2.0+01` is valid.
fn build_is_valid(build: Option<&str>) -> bool {
    build.is_none_or(|value| identifiers_are_valid(value, false))
}

/// Whether optional pre-release data is absent or a valid identifier sequence.
///
/// A pre-release identifier that is entirely numeric must not carry a leading
/// zero, so `1.2.0-01` is invalid while `1.2.0-rc.01` is also invalid because
/// `01` is numeric there too.
fn pre_release_is_valid(pre_release: Option<&str>) -> bool {
    pre_release.is_none_or(|value| identifiers_are_valid(value, true))
}

/// Whether `value` is a non-empty dot-separated identifier sequence.
fn identifiers_are_valid(value: &str, reject_numeric_leading_zero: bool) -> bool {
    !value.is_empty()
        && value.split('.').all(|identifier| {
            !identifier.is_empty()
                && identifier
                    .bytes()
                    .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-')
                && !(reject_numeric_leading_zero
                    && identifier.len() > 1
                    && identifier.bytes().all(|byte| byte.is_ascii_digit())
                    && identifier.starts_with('0'))
        })
}

/// Parse the major component as an unsigned decimal integer.
///
/// `u64::from_str` accepts a leading `+` (and surrounding whitespace), so the
/// shape is checked first to keep the contract strictly numeric and free of
/// leading zeroes.
fn parse_component(component: &str) -> Option<u64> {
    if !is_numeric_component(component) {
        return None;
    }
    component.parse().ok()
}

/// Marker type for the future IR crate boundary.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct IrBoundary;

#[cfg(test)]
mod tests;
