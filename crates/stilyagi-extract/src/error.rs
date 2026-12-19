//! Extraction error types and Markdown diagnostic conversion.

use core::fmt;

use stilyagi_markdown::{MarkdownIrPhase, rule_category};
use stilyagi_tree_sitter::{PythonExtractError, RustExtractError};

use crate::ExtractSyntax;

/// Extraction failures surfaced by the narrow v1 bridge.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum ExtractError {
    /// The requested syntax is part of the long-term model, but not yet
    /// implemented by the extractor.
    UnsupportedSyntax(ExtractSyntax),
    /// The caller provided a syntax name that is not part of the supported
    /// syntax vocabulary.
    UnknownSyntax(String),
    /// Markdown parsing or IR construction failed.
    MarkdownIr(MarkdownIrFailure),
    /// Python parsing or IR construction failed fatally.
    PythonIr(PythonExtractError),
    /// Rust parsing or IR construction failed fatally.
    RustIr(RustExtractError),
}

/// A cached IR document could not be restored through the Rust extraction
/// boundary.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum IrHydrationError {
    /// JSON syntax or known IR field types were invalid.
    InvalidJson(String),
    /// The document uses an IR schema version this extractor does not support.
    UnsupportedSchemaVersion(String),
    /// The document names a syntax outside the extractor's supported vocabulary.
    UnknownSyntax(String),
}

/// Upper bound on the size of [`ExtractError`], in bytes.
const EXTRACT_ERROR_SIZE_LIMIT_BYTES: usize = 128;

/// Compile-time guard that the error stays cheap to move across the
/// extraction boundary.
const _: () = assert!(
    core::mem::size_of::<ExtractError>() <= EXTRACT_ERROR_SIZE_LIMIT_BYTES,
    "ExtractError exceeded its declared size budget"
);

/// Structured Markdown IR diagnostic preserved across extraction boundaries.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MarkdownIrFailure {
    /// Diagnostic namespace that emitted the failure.
    pub source: String,
    /// Stable diagnostic rule identifier.
    pub rule_id: String,
    /// Human-readable diagnostic reason.
    pub reason: String,
    /// Ordered lower-level causes, when a producer provides them.
    pub causes: Vec<String>,
}

impl MarkdownIrFailure {
    /// Create a Markdown IR diagnostic without nested causes.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_extract::MarkdownIrFailure;
    ///
    /// let failure = MarkdownIrFailure::new("stilyagi-markdown", "invalid-heading", "bad heading");
    ///
    /// assert_eq!(failure.source, "stilyagi-markdown");
    /// assert_eq!(failure.rule_id, "invalid-heading");
    /// assert_eq!(failure.reason, "bad heading");
    /// assert!(failure.causes.is_empty());
    /// ```
    #[must_use]
    pub fn new(
        source: impl Into<String>,
        rule_id: impl Into<String>,
        reason: impl Into<String>,
    ) -> Self {
        Self {
            source: source.into(),
            rule_id: rule_id.into(),
            reason: reason.into(),
            causes: Vec::new(),
        }
    }

    /// Return the pipeline phase that produced this diagnostic.
    ///
    /// The phase is derived from the rule identifier, so a caller never has to
    /// parse the human-readable reason. Builder-produced node-span reasons
    /// still read `phase=parse`, while their structured phase is
    /// [`MarkdownIrPhase::Build`].
    ///
    /// # Returns
    ///
    /// The `MarkdownIrPhase` that owns the failure's rule identifier, or
    /// `MarkdownIrPhase::Other` when the identifier is outside the catalogue.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_extract::MarkdownIrFailure;
    /// use stilyagi_markdown::MarkdownIrPhase;
    ///
    /// let failure = MarkdownIrFailure::new(
    ///     "stilyagi-markdown",
    ///     "ir-line-index-mismatch",
    ///     "line index mismatch",
    /// );
    ///
    /// assert_eq!(
    ///     failure.phase(),
    ///     MarkdownIrPhase::Validate,
    ///     "an IR metadata rule must classify as the validate phase"
    /// );
    /// ```
    #[must_use]
    pub fn phase(&self) -> MarkdownIrPhase { MarkdownIrPhase::from_rule_id(&self.rule_id) }

    /// Return the stable catalogue category, or `"other"` for an unknown id.
    ///
    /// # Returns
    ///
    /// The catalogue identifier, which is bounded by construction, or
    /// `"other"` when the identifier is outside the catalogue.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_extract::MarkdownIrFailure;
    ///
    /// let failure = MarkdownIrFailure::new("stilyagi-markdown", "parser-panic", "panic");
    ///
    /// assert_eq!(
    ///     failure.category(),
    ///     "parser-panic",
    ///     "a catalogue rule must be its own category"
    /// );
    /// ```
    #[must_use]
    pub fn category(&self) -> &'static str { rule_category(&self.rule_id) }
}

impl From<markdown::message::Message> for MarkdownIrFailure {
    fn from(message: markdown::message::Message) -> Self {
        Self {
            source: *message.source,
            rule_id: *message.rule_id,
            reason: message.reason,
            causes: Vec::new(),
        }
    }
}

impl fmt::Display for MarkdownIrFailure {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(
            formatter,
            "{}:{}: {}",
            self.source, self.rule_id, self.reason
        )?;
        for cause in &self.causes {
            write!(formatter, "; caused by: {cause}")?;
        }
        Ok(())
    }
}

impl fmt::Display for ExtractError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::UnsupportedSyntax(syntax) => {
                write!(formatter, "{syntax} extraction is not implemented yet.")
            }
            Self::UnknownSyntax(syntax) => {
                write!(formatter, "unknown syntax '{syntax}'")
            }
            Self::MarkdownIr(diagnostic) => {
                write!(formatter, "markdown IR extraction failed: {diagnostic}")
            }
            Self::PythonIr(error) => write!(formatter, "python IR extraction failed: {error}"),
            Self::RustIr(error) => write!(formatter, "rust IR extraction failed: {error}"),
        }
    }
}

impl fmt::Display for IrHydrationError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::InvalidJson(error) => write!(formatter, "invalid IR JSON: {error}"),
            Self::UnsupportedSchemaVersion(version) => {
                write!(formatter, "unsupported IR schema version '{version}'")
            }
            Self::UnknownSyntax(syntax) => {
                write!(formatter, "unknown IR syntax '{syntax}'")
            }
        }
    }
}

impl std::error::Error for ExtractError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::PythonIr(error) => Some(error),
            Self::RustIr(error) => Some(error),
            _ => None,
        }
    }
}

impl std::error::Error for IrHydrationError {}
