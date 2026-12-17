Feature: PyO3 bridge structure

  Scenario: Bridge delegates the smoke greeting to the core crate
    Given the bridge can call the shared smoke greeting
    When the bridge produces a hello greeting
    Then the greeting matches the core crate greeting

  Scenario: Bridge greeting is not the legacy Python fallback
    Given the bridge can call the shared smoke greeting
    When the bridge produces a hello greeting
    Then the greeting is not the legacy Python fallback

  Scenario: Bridge extracts a Markdown document through the Rust boundary
    Given the bridge can call the Rust extraction entrypoint
    When the bridge extracts a Markdown document
    Then the extracted document reports Markdown syntax
    And the extracted document preserves one source-backed region

  Scenario: Bridge reports the caller-supplied Markdown path in canonical IR
    Given the bridge identity fixture is ready
    When the bridge extracts Markdown with a reported source path
    Then canonical IR retains the reported path and has no URI

  Scenario: Bridge registers the identity-complete extraction export
    Given the bridge identity fixture is ready
    When the bridge extracts Markdown with a path and URI
    Then canonical IR retains both identity components

  Scenario: Bridge extracts the shared Markdown fixture through the Rust boundary
    Given the bridge can call the Rust extraction entrypoint
    When the bridge extracts the shared Markdown fixture
    Then the extracted document reports Markdown syntax
    And the extracted document preserves the shared Markdown fixture

  Scenario: Bridge yields no regions for blank Markdown
    Given the bridge can call the Rust extraction entrypoint
    When the bridge extracts a blank Markdown document
    Then the extracted document reports Markdown syntax
    And the extracted document has no regions
