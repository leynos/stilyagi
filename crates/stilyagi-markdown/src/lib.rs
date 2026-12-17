//! Markdown-specific extraction support.

mod builder;
mod flatten;
mod node_kind;
mod observe;
mod region_emission;
mod rule_ids;
mod source_text;
mod validation;

use std::{any::Any, collections::BTreeMap, panic::catch_unwind};

use builder::MarkdownIrBuilder;
use markdown::{ParseOptions, mdast::Node, message::Message, to_mdast};
use observe::{record_document_attempt, record_extraction_outcome, record_fatal_error};
use rule_ids::{INVALID_NODE_SPAN, MISSING_NODE_SPAN, PARSER_PANIC};
pub use rule_ids::{MarkdownIrPhase, rule_category};
use stilyagi_ir::{
    DocumentMetadata,
    IrBuildContext,
    IrDocument,
    IrTree,
    ProducerMetadata,
    SourceIdentity,
    SourceSpan,
    suppression::suppressions_from_candidates,
};
pub(crate) use validation::validate_ir_consistency;

/// Marker type for the future Markdown extraction boundary.
#[derive(Debug, Default, Clone, Copy, PartialEq, Eq)]
pub struct MarkdownBoundary;

/// Parse Markdown into an mdast tree using the workspace parser choice.
///
/// # Errors
///
/// Returns the parser's structured message when the input cannot be parsed
/// with the configured `markdown-rs` options.
pub fn parse_markdown_ast(source: &str) -> Result<Node, Message> {
    parse_markdown_ast_with_context(
        source,
        &MarkdownDiagnosticContext {
            phase: "parse",
            path: "<unknown>",
            uri: "<unknown>",
        },
        |value| to_mdast(value, &markdown_parse_options()),
    )
}

#[cfg(test)]
fn parse_markdown_ast_with<F>(source: &str, parser: F) -> Result<Node, Message>
where
    F: FnOnce(&str) -> Result<Node, Message>,
{
    parse_markdown_ast_with_context(
        source,
        &MarkdownDiagnosticContext {
            phase: "parse",
            path: "<unknown>",
            uri: "<unknown>",
        },
        parser,
    )
}

/// Parses Markdown, converting a parser panic into a structured diagnostic
/// message.
fn parse_markdown_ast_with_context<F>(
    source: &str,
    context: &MarkdownDiagnosticContext<'_>,
    parser: F,
) -> Result<Node, Message>
where
    F: FnOnce(&str) -> Result<Node, Message>,
{
    catch_unwind(std::panic::AssertUnwindSafe(|| parser(source)))
        .unwrap_or_else(|payload| Err(parser_panic_message(payload.as_ref(), context)))
}

/// Returns the parser options used for all Markdown parsing: GFM plus
/// frontmatter.
fn markdown_parse_options() -> ParseOptions {
    let mut options = ParseOptions::gfm();
    options.constructs.frontmatter = true;
    options
}

/// Diagnostic fields attached to parser and validation messages.
struct MarkdownDiagnosticContext<'a> {
    /// Pipeline phase the message originates from.
    phase: &'a str,
    /// Source path reported in messages.
    path: &'a str,
    /// Source URI reported in messages.
    uri: &'a str,
}

/// Builds a structured parser message carrying the diagnostic context.
fn stilyagi_markdown_message(
    context: &MarkdownDiagnosticContext<'_>,
    rule_id: &'static str,
    detail: impl Into<String>,
) -> Message {
    Message {
        place: None,
        reason: format!(
            "phase={} path={} uri={} detail={}",
            context.phase,
            context.path,
            context.uri,
            detail.into(),
        ),
        rule_id: Box::new(rule_id.to_owned()),
        source: Box::new("stilyagi-markdown".to_owned()),
    }
}

/// Converts a caught panic payload into a structured parser message.
fn parser_panic_message(
    payload: &(dyn Any + Send),
    context: &MarkdownDiagnosticContext<'_>,
) -> Message {
    let reason = payload.downcast_ref::<&str>().map_or_else(
        || {
            payload
                .downcast_ref::<String>()
                .cloned()
                .unwrap_or_else(|| "unknown panic payload".to_owned())
        },
        |message| (*message).to_owned(),
    );
    stilyagi_markdown_message(
        context,
        PARSER_PANIC,
        format!("markdown parser panicked: {reason}"),
    )
}

/// Build a Markdown IR document envelope from source text and source identity.
///
/// The identity is the caller's and is recorded verbatim: this function neither
/// normalizes, validates, nor invents a path or URI. When a component is absent
/// the IR serializes `null`.
///
/// The `"<anonymous>"` label below is a diagnostic-only stand-in used in parser
/// and validation messages when the caller supplied no path or URI. It is never
/// written into the IR document.
///
/// This is the public Markdown document boundary. It emits a
/// `markdown_extraction` span and delegates to the single reporting point
/// that counts the attempt, reports any fatal failure once, and records the
/// outcome of a successful build.
///
/// # Errors
///
/// Returns the parser's structured message when `markdown-rs` cannot parse the
/// source with Stilyagi's Markdown options, when the AST cannot be turned into
/// IR, or when the built document fails consistency validation.
#[tracing::instrument(
    name = "markdown_extraction",
    skip(source, identity),
    fields(syntax = "markdown", source_len = source.len())
)]
pub fn markdown_ir_document(source: &str, identity: SourceIdentity) -> Result<IrDocument, Message> {
    markdown_ir_document_with_parser(source, identity, |value| {
        to_mdast(value, &markdown_parse_options())
    })
}

/// Builds and validates an IR document with an injectable parser.
///
/// The parser seam keeps panic and malformed-AST behaviour testable without
/// exposing it through the public extraction boundary. Attempts, fatal
/// failures, and completed outcomes all report from here, so a failure rate
/// computed as fatal errors over documents agrees whether the seam or the
/// public boundary is used. A successful build is recorded only after
/// validation has passed.
fn markdown_ir_document_with_parser(
    source: &str,
    identity: SourceIdentity,
    parser: impl FnOnce(&str) -> Result<Node, Message>,
) -> Result<IrDocument, Message> {
    record_document_attempt();
    let source_path = identity
        .path
        .clone()
        .unwrap_or_else(|| "<anonymous>".to_owned());
    let source_uri = identity
        .uri
        .clone()
        .unwrap_or_else(|| "<anonymous>".to_owned());
    let context = IrBuildContext::new(
        DocumentMetadata::markdown(identity, source),
        vec![markdown_producer()],
    );

    let contexts = MarkdownDiagnosticContexts {
        parse: MarkdownDiagnosticContext {
            phase: "parse",
            path: &source_path,
            uri: &source_uri,
        },
        validate: MarkdownDiagnosticContext {
            phase: "validate",
            path: &source_path,
            uri: &source_uri,
        },
    };
    let document = markdown_ir_document_with_context(source, context, &contexts, parser)
        .inspect_err(|error| record_fatal_error(error, &source_path, &source_uri))?;
    record_extraction_outcome(&document);
    Ok(document)
}

/// Diagnostic contexts for the two reporting phases of one document build.
struct MarkdownDiagnosticContexts<'a> {
    /// Context for parser and AST-building diagnostics.
    parse: MarkdownDiagnosticContext<'a>,
    /// Context for consistency-validation diagnostics.
    validate: MarkdownDiagnosticContext<'a>,
}

/// Builds and validates an IR document using the supplied diagnostic contexts.
fn markdown_ir_document_with_context(
    source: &str,
    context: IrBuildContext,
    contexts: &MarkdownDiagnosticContexts<'_>,
    parser: impl FnOnce(&str) -> Result<Node, Message>,
) -> Result<IrDocument, Message> {
    let parse_context = &contexts.parse;
    let validation_context = &contexts.validate;
    let ast = parse_markdown_ast_with_context(source, parse_context, parser)?;
    let mut document = IrDocument::empty(context.document, context.producers, source);
    document.trees.push(IrTree {
        id: "t0".to_owned(),
        family: "mdast".to_owned(),
        syntax: "markdown".to_owned(),
        root: String::new(),
    });

    let mut builder = MarkdownIrBuilder::new(source);
    let root_id = builder.push_node(&ast, None, parse_context)?;
    if let Some(tree) = document.trees.first_mut() {
        tree.root = root_id;
    }
    document.nodes = builder.nodes;
    document.regions = builder.regions;
    let suppression_candidates = builder.suppression_candidates;
    let (suppressions, errors) = suppressions_from_candidates(suppression_candidates);
    document.suppressions = suppressions;
    document.errors.extend(errors);

    validate_ir_consistency(&document, source, validation_context)?;
    Ok(document)
}

/// Version of the `markdown-rs` parser recorded as the IR producer version.
///
/// `markdown-rs` does not expose its own version at compile time, so this
/// mirrors the `markdown` dependency pinned in the workspace `Cargo.toml`.
/// Update both together when the parser is upgraded.
const MARKDOWN_RS_VERSION: &str = "1.0.0";

/// Returns the producer metadata describing the Markdown parser and options.
fn markdown_producer() -> ProducerMetadata {
    let mut options = BTreeMap::new();
    options.insert("gfm".to_owned(), serde_json::json!(true));
    options.insert("frontmatter".to_owned(), serde_json::json!(true));
    ProducerMetadata {
        kind: "markdown".to_owned(),
        name: "markdown-rs".to_owned(),
        version: MARKDOWN_RS_VERSION.to_owned(),
        options,
    }
}

/// Returns the source span of a node, or a diagnostic when it is missing or
/// invalid.
fn source_span(
    node: &Node,
    context: &MarkdownDiagnosticContext<'_>,
) -> Result<SourceSpan, Message> {
    let Some(position) = node.position() else {
        return Err(stilyagi_markdown_message(
            context,
            MISSING_NODE_SPAN,
            "node has no source position",
        ));
    };
    let Some(source_span) = SourceSpan::new(position.start.offset, position.end.offset) else {
        return Err(stilyagi_markdown_message(
            context,
            INVALID_NODE_SPAN,
            "node position start was greater than end",
        ));
    };

    Ok(source_span)
}

#[cfg(test)]
mod tests;
