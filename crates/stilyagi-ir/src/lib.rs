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
/// pre-release (`-rc.1`) and build metadata (`+build.1`). Only the numeric
/// core decides compatibility, but a malformed suffix rejects the whole
/// string, so an invalid version never compares equal to a real major.
fn major_of(version: &str) -> Option<u64> {
    let (without_build, build) = split_suffix(version, '+');
    let (core, pre_release) = split_suffix(without_build, '-');
    if !suffix_is_valid(build) || !suffix_is_valid(pre_release) {
        return None;
    }

    let mut parts = core.split('.');
    let major = parse_component(parts.next()?)?;
    parse_component(parts.next()?)?;
    parse_component(parts.next()?)?;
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

/// Whether an optional semantic-version suffix is absent or a non-empty
/// sequence of dot-separated identifiers.
fn suffix_is_valid(suffix: Option<&str>) -> bool {
    suffix.is_none_or(|value| {
        !value.is_empty()
            && value.split('.').all(|identifier| {
                !identifier.is_empty()
                    && identifier
                        .bytes()
                        .all(|byte| byte.is_ascii_alphanumeric() || byte == b'-')
            })
    })
}

/// Parse one unsigned decimal version component.
///
/// `u64::from_str` accepts a leading `+` (and surrounding whitespace), so the
/// digits are checked before parsing to keep the contract strictly numeric.
fn parse_component(component: &str) -> Option<u64> {
    if component.is_empty() || !component.bytes().all(|byte| byte.is_ascii_digit()) {
        return None;
    }
    component.parse().ok()
}

/// Marker type for the future IR crate boundary.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct IrBoundary;

#[cfg(test)]
mod tests;
