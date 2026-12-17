//! Fixture I/O helpers for reading repository test fixtures.
//!
//! Each read validates and normalizes a relative path before opening a
//! repository-root `cap_std::fs::Dir`. Confinement to that root comes from
//! `cap-std` semantics and has no local confinement test. Reads can reach
//! outside the corpus directory. The plain `PathBuf` from `corpus_fixture_path`
//! carries no capability protection.
//!
//! Five other crates use these readers, which `stilyagi-test-support`
//! re-exports. The developers' guide confines root resolution to the fixture
//! crates so individual consumers do not duplicate discovery logic. Callers
//! receive invalid-path failures as [`crate::fixture_paths::FixturePathError`]
//! through [`FixtureReadError`] and I/O failures as [`std::io::Error`] through
//! [`FixtureReadError`].

use std::path::{Path, PathBuf};

use cap_std::{ambient_authority, fs::Dir};

use crate::fixture_paths::{FixturePathError, normalize_repository_path};

/// Failure raised when reading a corpus fixture.
#[derive(Debug)]
pub enum FixtureReadError {
    /// The requested path or fixture crate layout was invalid.
    InvalidPath(FixturePathError),
    /// The fixture could not be read from disk.
    Io(std::io::Error),
}

impl std::fmt::Display for FixtureReadError {
    fn fmt(&self, formatter: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::InvalidPath(error) => write!(formatter, "{error}"),
            Self::Io(error) => write!(formatter, "{error}"),
        }
    }
}

impl std::error::Error for FixtureReadError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::InvalidPath(error) => Some(error),
            Self::Io(error) => Some(error),
        }
    }
}

impl From<FixturePathError> for FixtureReadError {
    fn from(error: FixturePathError) -> Self { Self::InvalidPath(error) }
}

impl From<std::io::Error> for FixtureReadError {
    fn from(error: std::io::Error) -> Self { Self::Io(error) }
}

/// Open the repository root as a capability-scoped directory.
fn repository_dir() -> Result<Dir, FixtureReadError> {
    let root = crate::fixture_paths::repository_root()?;
    Dir::open_ambient_dir(root, ambient_authority()).map_err(FixtureReadError::from)
}

/// Read a repository-relative corpus fixture as UTF-8 text.
///
/// # Errors
///
/// Returns an error if the fixture path is invalid or cannot be read.
pub fn read_corpus_fixture(relative_path: impl AsRef<Path>) -> Result<String, FixtureReadError> {
    let path = normalize_repository_path(relative_path)?;
    let repository = repository_dir()?;
    Ok(repository.read_to_string(path)?)
}

/// Read a repository-relative corpus fixture as raw bytes.
///
/// # Errors
///
/// Returns an error if the fixture path is invalid or cannot be read.
pub fn read_corpus_fixture_bytes(
    relative_path: impl AsRef<Path>,
) -> Result<Vec<u8>, FixtureReadError> {
    let path = normalize_repository_path(relative_path)?;
    let repository = repository_dir()?;
    Ok(repository.read(path)?)
}

/// List entries in a repository-relative fixture directory.
///
/// # Errors
///
/// Returns an error if the directory path is invalid or cannot be read.
pub fn fixture_paths_in(relative_dir: impl AsRef<Path>) -> Result<Vec<String>, FixtureReadError> {
    let directory = normalize_repository_path(relative_dir)?;
    let repository = repository_dir()?;
    let mut paths = Vec::new();
    for entry_result in repository.read_dir(&directory)? {
        let entry = entry_result?;
        let mut path = PathBuf::from(&directory);
        path.push(entry.file_name());
        paths.push(normalize_repository_path(path)?);
    }
    paths.sort();
    Ok(paths)
}

#[cfg(test)]
mod tests {
    //! Tests for repository-relative fixture reading helpers.

    use super::{fixture_paths_in, read_corpus_fixture, read_corpus_fixture_bytes};

    #[test]
    fn fixture_paths_in_returns_sorted_paths() {
        let paths = fixture_paths_in("tests/fixtures/corpus/markdown/valid")
            .expect("valid Markdown fixture directory should be readable");
        assert!(paths.contains(
            &"tests/fixtures/corpus/markdown/valid/heading-table-link-suppression.md".to_owned()
        ));
        assert!(
            paths.len() > 1,
            "ordering coverage requires multiple Markdown fixtures"
        );
        let mut sorted_paths = paths.clone();
        sorted_paths.sort();

        assert_eq!(paths, sorted_paths);
    }

    #[test]
    fn read_corpus_fixture_reads_text_and_bytes() {
        let path = "tests/fixtures/corpus/markdown/valid/heading-table-link-suppression.md";
        let text = read_corpus_fixture(path).expect("shared Markdown fixture should be readable");
        let bytes = read_corpus_fixture_bytes(path)
            .expect("shared Markdown fixture bytes should be readable");

        assert!(text.starts_with("# Fixture Heading\n"));
        assert_eq!(bytes, text.as_bytes());
    }
}
