//! Source identity value object for IR metadata construction.

/// Caller-supplied source identity for IR metadata.
///
/// Both fields are optional because extraction starts from text, which has no
/// inherent identity: a caller may hold a file, a URI, both, or neither. The
/// IR records the values verbatim and never normalizes, validates, or
/// synthesizes them, so a caller that supplies no identity gets `null` fields
/// rather than a fabricated memory path.
///
/// # Examples
///
/// ```
/// use stilyagi_ir::SourceIdentity;
///
/// let anonymous = SourceIdentity::anonymous();
/// assert_eq!(
///     (anonymous.path, anonymous.uri),
///     (None, None),
///     "anonymous identity must leave both components absent",
/// );
///
/// let identified = SourceIdentity::new(
///     Some("docs/guide.md".to_owned()),
///     Some("urn:stilyagi:guide".to_owned()),
/// );
/// assert_eq!(
///     identified.path.as_deref(),
///     Some("docs/guide.md"),
///     "the supplied path must be recorded verbatim",
/// );
/// assert_eq!(
///     identified.uri.as_deref(),
///     Some("urn:stilyagi:guide"),
///     "the supplied URI must be recorded verbatim",
/// );
/// ```
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SourceIdentity {
    /// Repository-relative or display path when available.
    ///
    /// Recorded verbatim. It names the source for reporting; it is not a
    /// filesystem location the IR may resolve and never authorizes a write.
    pub path: Option<String>,
    /// Stable source URI when available.
    ///
    /// The slot for any stable identity the caller already holds, such as a
    /// `file:` URL, a `urn:`, or a package resource name.
    pub uri: Option<String>,
}

impl SourceIdentity {
    /// Create anonymous source identity for string-only extraction.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_ir::SourceIdentity;
    ///
    /// let identity = SourceIdentity::anonymous();
    /// assert!(
    ///     identity.path.is_none() && identity.uri.is_none(),
    ///     "anonymous identity must not synthesize a path or URI",
    /// );
    /// ```
    #[must_use]
    pub const fn anonymous() -> Self {
        Self {
            path: None,
            uri: None,
        }
    }

    /// Create source identity from explicit optional components.
    ///
    /// # Examples
    ///
    /// ```
    /// use stilyagi_ir::SourceIdentity;
    ///
    /// let identity = SourceIdentity::new(None, Some("urn:isbn:9780131103627".to_owned()));
    /// assert_eq!(
    ///     identity.uri.as_deref(),
    ///     Some("urn:isbn:9780131103627"),
    ///     "the supplied URI must be recorded verbatim",
    /// );
    /// assert!(
    ///     identity.path.is_none(),
    ///     "an identity supplied without a path must keep the path absent",
    /// );
    /// ```
    #[must_use]
    pub const fn new(path: Option<String>, uri: Option<String>) -> Self { Self { path, uri } }
}
