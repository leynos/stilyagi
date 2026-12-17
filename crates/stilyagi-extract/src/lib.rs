//! Source extraction orchestration for the first Rust-to-Python bridge.

use core::{fmt, str::FromStr};
mod error;

mod region;

pub use error::{ExtractError, IrHydrationError, MarkdownIrFailure};
pub use region::{ExtractRegion, RegionKind};
pub use stilyagi_ir::SourceIdentity;
use stilyagi_ir::{IrBoundary, IrDocument, is_compatible_schema_version, validation::SourceFormat};
use stilyagi_markdown::{MarkdownBoundary, markdown_ir_document};
pub use stilyagi_tree_sitter::{PythonExtractError, RustExtractError};
use stilyagi_tree_sitter::{
    TreeSitterBoundary,
    python_docstring_ir_document,
    rust_doc_comment_ir_document,
};

/// Supported source syntaxes for the initial extraction boundary.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ExtractSyntax {
    /// Markdown prose extracted directly from `.md` sources.
    Markdown,
    /// Python docstring prose extracted with owner metadata.
    PythonDocstring,
    /// Rust documentation-comment extraction, reserved for a later slice.
    RustDocComment,
}

impl ExtractSyntax {
    /// Ordered list of the stable syntax spellings exposed through the bridge.
    pub const ALL: [Self; 3] = [Self::Markdown, Self::PythonDocstring, Self::RustDocComment];

    /// Return the stable Python-facing syntax spelling.
    #[must_use]
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::Markdown => "markdown",
            Self::PythonDocstring => "python_docstring",
            Self::RustDocComment => "rust_doc_comment",
        }
    }

    /// Return the source format this extractor consumes.
    ///
    /// The source format is what the IR envelope records in
    /// `document.syntax`; the extractor identity is this type. A format that
    /// more than one extractor could consume has no single answer here, so a
    /// future second Python or Rust extractor must extend this mapping
    /// deliberately rather than inherit a guess.
    ///
    /// # Returns
    ///
    /// The [`SourceFormat`] this extractor reads.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_extract::ExtractSyntax;
    /// use stilyagi_ir::validation::SourceFormat;
    ///
    /// assert_eq!(
    ///     ExtractSyntax::PythonDocstring.source_format(),
    ///     SourceFormat::Python,
    ///     "the Python docstring extractor reads Python source",
    /// );
    /// ```
    #[must_use]
    pub const fn source_format(self) -> SourceFormat {
        match self {
            Self::Markdown => SourceFormat::Markdown,
            Self::PythonDocstring => SourceFormat::Python,
            Self::RustDocComment => SourceFormat::Rust,
        }
    }

    /// Return the extractor that consumes `format`, when there is exactly one.
    ///
    /// # Parameters
    ///
    /// - `format`: the source format read from an IR document's metadata.
    ///
    /// # Returns
    ///
    /// The single [`ExtractSyntax`] that reads `format`.
    ///
    /// # Errors
    ///
    /// Returns [`IrHydrationError::AmbiguousFormat`] when several extractors
    /// could consume the same source format, because choosing one silently
    /// would misattribute the hydrated document. Returns
    /// [`IrHydrationError::UnknownSyntax`] when no extractor reads `format`.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_extract::ExtractSyntax;
    /// use stilyagi_ir::validation::SourceFormat;
    ///
    /// assert_eq!(
    ///     ExtractSyntax::for_format(SourceFormat::Rust),
    ///     Ok(ExtractSyntax::RustDocComment),
    ///     "Rust source is read by the Rust doc-comment extractor",
    /// );
    /// ```
    pub fn for_format(format: SourceFormat) -> Result<Self, IrHydrationError> {
        let mut matched: Option<Self> = None;
        for syntax in Self::ALL {
            if syntax.source_format() != format {
                continue;
            }
            if matched.is_some() {
                return Err(IrHydrationError::AmbiguousFormat(
                    format.as_str().to_owned(),
                ));
            }
            matched = Some(syntax);
        }
        matched.ok_or_else(|| IrHydrationError::UnknownSyntax(format.as_str().to_owned()))
    }
}

impl fmt::Display for ExtractSyntax {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.as_str())
    }
}

impl FromStr for ExtractSyntax {
    type Err = ExtractError;

    fn from_str(value: &str) -> Result<Self, Self::Err> {
        match value {
            "markdown" => Ok(Self::Markdown),
            "python_docstring" => Ok(Self::PythonDocstring),
            "rust_doc_comment" => Ok(Self::RustDocComment),
            _ => Err(ExtractError::UnknownSyntax(value.to_owned())),
        }
    }
}

// Kept beside `FromStr` so existing `ExtractSyntax::try_from(&str)` callers keep
// compiling; both routes share one vocabulary table.
impl TryFrom<&str> for ExtractSyntax {
    type Error = ExtractError;

    fn try_from(value: &str) -> Result<Self, Self::Error> { value.parse() }
}

/// Partial document payload returned by the first extraction slice.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ExtractDocument {
    /// Syntax family the document was extracted from.
    syntax: ExtractSyntax,
    /// Extracted regions in document order.
    regions: Vec<ExtractRegion>,
    /// Full IR document, once the syntax produces one.
    ir: Option<IrDocument>,
}

impl ExtractDocument {
    /// Create a partial document with the supplied syntax and regions.
    #[must_use]
    pub const fn new(syntax: ExtractSyntax, regions: Vec<ExtractRegion>) -> Self {
        Self {
            syntax,
            regions,
            ir: None,
        }
    }

    /// Attach the full IR document envelope to this extraction payload.
    #[must_use]
    pub fn with_ir(mut self, ir: IrDocument) -> Self {
        self.ir = Some(ir);
        self
    }

    /// Return the syntax represented by the document.
    #[must_use]
    pub const fn syntax(&self) -> ExtractSyntax { self.syntax }

    /// Return the extracted prose regions.
    #[must_use]
    pub fn regions(&self) -> &[ExtractRegion] { &self.regions }

    /// Return the full IR document envelope when this syntax provides one.
    #[must_use]
    pub const fn ir(&self) -> Option<&IrDocument> { self.ir.as_ref() }
}

/// Marker type for the future extraction orchestration boundary.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct ExtractBoundary {
    /// Placeholder for Markdown extraction support.
    markdown: MarkdownBoundary,
    /// Placeholder for tree-sitter extraction support.
    tree_sitter: TreeSitterBoundary,
    /// Placeholder for IR construction support.
    ir: IrBoundary,
}

impl ExtractBoundary {
    /// Return the placeholder Markdown extraction boundary.
    #[must_use]
    pub const fn markdown(&self) -> &MarkdownBoundary { &self.markdown }

    /// Return the placeholder tree-sitter extraction boundary.
    #[must_use]
    pub const fn tree_sitter(&self) -> &TreeSitterBoundary { &self.tree_sitter }

    /// Return the placeholder IR construction boundary.
    #[must_use]
    pub const fn ir(&self) -> &IrBoundary { &self.ir }
}

/// Extract a minimal document-shaped payload for the supported syntax.
///
/// Extraction begins from text, which carries no identity of its own, so the
/// resulting IR records anonymous source metadata: `document.path` and
/// `document.uri` are both `null`. This is the correct result for a caller
/// holding only a string; it is not a placeholder to be replaced later.
///
/// A caller that knows where the text came from should call
/// [`extract_document_with_source_identity`] instead.
///
/// # Errors
///
/// Returns [`ExtractError::UnsupportedSyntax`] when the syntax is part of the
/// current model vocabulary but not yet implemented. Returns
/// [`ExtractError::MarkdownIr`] when Markdown parsing or IR construction fails.
/// Returns [`ExtractError::PythonIr`] when Python parsing or IR construction
/// fails fatally.
/// Returns [`ExtractError::UnknownSyntax`] only when a caller first converts an
/// arbitrary string into [`ExtractSyntax`] via `TryFrom<&str>`.
///
/// # Examples
///
/// ```
/// use stilyagi_extract::{ExtractSyntax, extract_document};
///
/// let extracted = extract_document("# Heading", ExtractSyntax::Markdown)
///     .expect("expected Markdown extraction");
/// let ir = extracted.ir().expect("expected canonical Markdown IR");
///
/// assert_eq!(
///     ir.document.path, None,
///     "anonymous extraction must record no source path",
/// );
/// assert_eq!(
///     ir.document.uri, None,
///     "anonymous extraction must record no source URI",
/// );
/// ```
pub fn extract_document(
    source: &str,
    syntax: ExtractSyntax,
) -> Result<ExtractDocument, ExtractError> {
    extract_document_with_source_identity(source, syntax, SourceIdentity::anonymous())
}

/// Extract a minimal document-shaped payload with caller-supplied identity.
///
/// The identity belongs to the caller. Both components are recorded in IR
/// metadata exactly as supplied: the extractor does not normalize, validate, or
/// synthesize a path or URI, and it never derives one from the source text. A
/// `None` component is serialized as `null`.
///
/// Identity is metadata only. It does not participate in the content hash, the
/// line index, region extraction, or any other IR content, and it never
/// authorizes a write.
///
/// # Errors
///
/// Returns [`ExtractError::UnsupportedSyntax`] when the syntax is part of the
/// current model vocabulary but not yet implemented. Returns
/// [`ExtractError::MarkdownIr`] when Markdown parsing or IR construction fails.
/// Returns [`ExtractError::PythonIr`] when Python parsing or IR construction
/// fails fatally.
/// Returns [`ExtractError::UnknownSyntax`] only when a caller first converts an
/// arbitrary string into [`ExtractSyntax`] via `TryFrom<&str>`.
///
/// # Examples
///
/// ```
/// use stilyagi_extract::{ExtractSyntax, SourceIdentity, extract_document_with_source_identity};
///
/// let identity = SourceIdentity::new(
///     Some("docs/guide.md".to_owned()),
///     Some("urn:stilyagi:guide".to_owned()),
/// );
/// let extracted =
///     extract_document_with_source_identity("# Heading", ExtractSyntax::Markdown, identity)
///         .expect("expected identity-aware Markdown extraction");
/// let ir = extracted.ir().expect("expected canonical Markdown IR");
///
/// assert_eq!(
///     ir.document.path.as_deref(),
///     Some("docs/guide.md"),
///     "the caller-supplied path must reach the IR metadata verbatim",
/// );
/// assert_eq!(
///     ir.document.uri.as_deref(),
///     Some("urn:stilyagi:guide"),
///     "the caller-supplied URI must reach the IR metadata verbatim",
/// );
/// ```
pub fn extract_document_with_source_identity(
    source: &str,
    syntax: ExtractSyntax,
    identity: SourceIdentity,
) -> Result<ExtractDocument, ExtractError> {
    match syntax {
        ExtractSyntax::Markdown => extract_markdown_document(source, identity),
        ExtractSyntax::PythonDocstring => extract_document_from_ir(
            source,
            identity,
            ExtractSyntax::PythonDocstring,
            python_docstring_ir_document,
            ExtractError::PythonIr,
        ),
        ExtractSyntax::RustDocComment => extract_document_from_ir(
            source,
            identity,
            ExtractSyntax::RustDocComment,
            rust_doc_comment_ir_document,
            ExtractError::RustIr,
        ),
    }
}

/// Restore a canonical IR document through the shared Rust bridge model.
///
/// The restored payload retains the canonical regions and source identity
/// carried in the IR document. This is intended for validated cache hydration;
/// callers remain responsible for checking their cache key and content hash.
///
/// # Errors
///
/// Returns [`IrHydrationError::InvalidJson`] when JSON syntax or known fields
/// are malformed, [`IrHydrationError::UnsupportedSchemaVersion`] when the IR
/// document's schema major differs from this reader's (RFC 0001 §9),
/// [`IrHydrationError::UnknownSyntax`] when `document.syntax` names no known
/// source format, and [`IrHydrationError::AmbiguousFormat`] when several
/// extractors consume that format.
///
/// # Examples
///
/// ```
/// use stilyagi_extract::{ExtractSyntax, extract_document, hydrate_ir_json};
///
/// let extracted = extract_document("# Heading", ExtractSyntax::Markdown)
///     .expect("expected Markdown extraction");
/// let ir_json = extracted
///     .ir()
///     .expect("expected canonical Markdown IR")
///     .to_canonical_json()
///     .expect("expected canonical IR JSON");
/// let restored = hydrate_ir_json(&ir_json).expect("expected IR hydration");
///
/// assert_eq!(
///     restored.ir(),
///     extracted.ir(),
///     "hydration must restore the identical IR",
/// );
/// ```
pub fn hydrate_ir_json(json: &str) -> Result<ExtractDocument, IrHydrationError> {
    let ir = IrDocument::from_json(json)
        .map_err(|error| IrHydrationError::InvalidJson(error.to_string()))?;
    // RFC 0001 §9: reject an unknown major, accept a same-major document.
    if !is_compatible_schema_version(&ir.schema_version) {
        return Err(IrHydrationError::UnsupportedSchemaVersion(
            ir.schema_version,
        ));
    }
    // The envelope records the source *format* (`python`), not the extractor
    // identity (`python_docstring`); map between them explicitly rather than
    // reading a format back through the extractor's own string table.
    let syntax = ExtractSyntax::for_format(
        ir.document
            .source_format()
            .ok_or_else(|| IrHydrationError::UnknownSyntax(ir.document.syntax.clone()))?,
    )?;
    let regions = ir
        .regions
        .iter()
        .map(|region| ExtractRegion::new(region.kind.clone(), region.text.clone()))
        .collect();
    Ok(ExtractDocument::new(syntax, regions).with_ir(ir))
}

/// Keeps Markdown bridge regions coarse while canonical IR retains detail.
///
/// For example, `"# Heading"` returns one bridge-only `Document` region and
/// attaches canonical IR that retains the heading structure.
fn extract_markdown_document(
    source: &str,
    identity: SourceIdentity,
) -> Result<ExtractDocument, ExtractError> {
    extract_markdown_document_with(source, |markdown_source| {
        markdown_ir_document(markdown_source, identity)
    })
}

/// Injects Markdown IR construction so tests can isolate the extraction boundary.
///
/// For example, a supplied heading IR yields one `Document` region and returns
/// that exact IR on the extraction document.
fn extract_markdown_document_with<E>(
    source: &str,
    build_ir: impl FnOnce(&str) -> Result<IrDocument, E>,
) -> Result<ExtractDocument, ExtractError>
where
    E: Into<MarkdownIrFailure>,
{
    let ir = build_ir(source).map_err(|error| ExtractError::MarkdownIr(error.into()))?;
    let regions = if source.trim().is_empty() {
        Vec::new()
    } else {
        vec![ExtractRegion::new_typed(RegionKind::Document, source)]
    };
    Ok(ExtractDocument::new(ExtractSyntax::Markdown, regions).with_ir(ir))
}

/// Derives bridge regions from canonical IR rather than re-encoding source syntax.
///
/// For example, a `python_docstring` IR region becomes an equally named bridge
/// region and remains attached to the returned extraction document.
#[expect(
    clippy::too_many_arguments,
    reason = "the private helper's five parameters are its extraction boundary"
)]
fn extract_document_from_ir<E>(
    source: &str,
    identity: SourceIdentity,
    syntax: ExtractSyntax,
    build_ir: impl FnOnce(&str, SourceIdentity) -> Result<IrDocument, E>,
    map_err: impl FnOnce(E) -> ExtractError,
) -> Result<ExtractDocument, ExtractError> {
    let ir = build_ir(source, identity).map_err(map_err)?;
    let regions = ir
        .regions
        .iter()
        .map(|region| ExtractRegion::new(region.kind.clone(), region.text.clone()))
        .collect();

    Ok(ExtractDocument::new(syntax, regions).with_ir(ir))
}

#[cfg(test)]
mod snapshot_update_probe_tests;
#[cfg(test)]
mod tests;
