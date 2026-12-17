//! Envelope metadata, schema-version, and source-format checks.

use std::{fmt, str::FromStr};

use crate::{
    DocumentMetadata,
    IrDocument,
    content_hash_for,
    line_index_for,
    validation::EnvelopeFinding,
};

/// A source *format*, such as `markdown`, `python`, or `rust`.
///
/// This is deliberately distinct from an extractor identity. RFC 0001 §4
/// defines `document.syntax` as the source format; the extractor that produced
/// the envelope is a separate concept carried by `ExtractSyntax` in
/// `stilyagi-extract` and `model.Syntax` in Python. Conflating them made
/// canonical IR from the Python and Rust producers unhydratable.
///
/// # Examples
///
/// ```
/// use stilyagi_ir::validation::SourceFormat;
///
/// assert_eq!(
///     SourceFormat::try_from("python"),
///     Ok(SourceFormat::Python),
///     "python must convert to the Python format",
/// );
/// assert_eq!(
///     SourceFormat::Markdown.as_str(),
///     "markdown",
///     "the Markdown format spells itself markdown",
/// );
/// ```
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum SourceFormat {
    /// Markdown prose.
    Markdown,
    /// Python source.
    Python,
    /// Rust source.
    Rust,
}

impl SourceFormat {
    /// Every source format the v1 pipeline recognizes, in canonical order.
    pub const ALL: &'static [Self] = &[Self::Markdown, Self::Python, Self::Rust];

    /// Return the stable serialized spelling for this format.
    ///
    /// # Returns
    ///
    /// The stable lowercase spelling, such as `"markdown"`.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Markdown => "markdown",
            Self::Python => "python",
            Self::Rust => "rust",
        }
    }
}

impl fmt::Display for SourceFormat {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.as_str())
    }
}

/// Error returned when a string is not a known source format.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct InvalidSourceFormat {
    /// The rejected spelling, kept verbatim so callers can echo it back.
    value: String,
}

impl InvalidSourceFormat {
    /// Return the rejected format spelling.
    ///
    /// # Returns
    ///
    /// The spelling that failed to parse, so callers can echo it back.
    #[must_use]
    pub fn value(&self) -> &str { &self.value }
}

impl fmt::Display for InvalidSourceFormat {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(formatter, "unknown IR source format '{}'", self.value)
    }
}

impl std::error::Error for InvalidSourceFormat {}

impl FromStr for SourceFormat {
    type Err = InvalidSourceFormat;

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        match value {
            "markdown" => Ok(Self::Markdown),
            "python" => Ok(Self::Python),
            "rust" => Ok(Self::Rust),
            _ => Err(InvalidSourceFormat {
                value: value.to_owned(),
            }),
        }
    }
}

// Kept beside `FromStr` so existing `try_from(&str)` callers keep compiling;
// both routes share one vocabulary table.
impl TryFrom<&str> for SourceFormat {
    type Error = InvalidSourceFormat;

    fn try_from(value: &str) -> Result<Self, Self::Error> { value.parse() }
}

impl DocumentMetadata {
    /// Return the declared source format when it is a known format.
    ///
    /// # Returns
    ///
    /// The [`SourceFormat`] matching `syntax`, or `None` when it is unknown.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_ir::{DocumentMetadata, validation::SourceFormat};
    ///
    /// let metadata = DocumentMetadata::new("python", None, None, "");
    /// assert_eq!(
    ///     metadata.source_format(),
    ///     Some(SourceFormat::Python),
    ///     "python metadata must expose the Python format",
    /// );
    ///
    /// let unknown = DocumentMetadata::new("scratch", None, None, "");
    /// assert_eq!(
    ///     unknown.source_format(),
    ///     None,
    ///     "an unknown syntax has no declared format",
    /// );
    /// ```
    #[must_use]
    pub fn source_format(&self) -> Option<SourceFormat> {
        SourceFormat::try_from(self.syntax.as_str()).ok()
    }
}

/// Render a metadata finding for [`EnvelopeFinding`]'s `Display`.
pub(super) fn render(finding: &EnvelopeFinding, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
    match finding {
        EnvelopeFinding::ContentHashMismatch { actual, expected } => {
            write!(
                formatter,
                "content_hash mismatch expected={expected} actual={actual}"
            )
        }
        EnvelopeFinding::LineIndexMismatch { actual, expected } => {
            write!(
                formatter,
                "line_index mismatch expected={expected:?} actual={actual:?}"
            )
        }
        EnvelopeFinding::DocumentSyntaxUnknown { syntax } => {
            write!(formatter, "document syntax unknown {syntax}")
        }
        _ => render_unexpected(finding, formatter),
    }
}

/// Diagnose a finding routed to the wrong family renderer.
pub(super) fn render_unexpected(
    finding: &EnvelopeFinding,
    formatter: &mut fmt::Formatter<'_>,
) -> fmt::Result {
    debug_assert!(false, "finding routed to the wrong renderer: {finding:?}");
    write!(formatter, "unrendered envelope finding {finding:?}")
}

/// Check that the declared format is known, and that the content hash and line
/// index describe `source`.
pub(super) fn validate_metadata(
    document: &IrDocument,
    source: &str,
) -> Result<(), EnvelopeFinding> {
    if document.document.source_format().is_none() {
        return Err(EnvelopeFinding::DocumentSyntaxUnknown {
            syntax: document.document.syntax.clone(),
        });
    }

    let expected_hash = content_hash_for(source);
    if document.document.content_hash != expected_hash {
        return Err(EnvelopeFinding::ContentHashMismatch {
            actual: document.document.content_hash.clone(),
            expected: expected_hash,
        });
    }

    let expected_line_index = line_index_for(source);
    if document.line_index != expected_line_index {
        return Err(EnvelopeFinding::LineIndexMismatch {
            actual: document.line_index.clone(),
            expected: expected_line_index,
        });
    }

    Ok(())
}
