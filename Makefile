MDLINT ?= markdownlint-cli2
# `make fmt` and `make check-fmt` call mdtablefix directly. `--git` selects the
# Markdown files Git tracks and `--include-untracked` adds the untracked files
# Git does not ignore, so a new document is formatted before it is staged.
# Both modes need mdtablefix 0.6.0 or later; CI pins the version at the
# install-mdtablefix step.
MDTABLEFIX ?= mdtablefix
MDTABLEFIX_SELECT = --git --include-untracked
MDTABLEFIX_RULES = --wrap --renumber --breaks --ellipsis --fences
NIXIE ?= nixie
CARGO ?= cargo
WHITAKER ?= whitaker
# The Dylint lint libraries Whitaker loads. `--all` loads every discovered
# library; the package and target scope is `$(CARGO_FLAGS)` after `--`.
WHITAKER_LIBRARIES ?= --all
# `install-build-tools` unpacks the pinned mold under this prefix. Its `bin/`
# leads PATH for every target, so the pinned release beats a distribution one
# when `-fuse-ld=mold` resolves the linker, and `check-build-tools` reports the
# same binary the link step will use.
BUILD_TOOLS_PREFIX ?= $(HOME)/.local
export BUILD_TOOLS_PREFIX
export PATH := $(BUILD_TOOLS_PREFIX)/bin:$(HOME)/.cargo/bin:$(HOME)/.local/bin:$(HOME)/.bun/bin:$(PATH)
WORKSPACE_MANIFEST ?= Cargo.toml
PYEXT_MANIFEST ?= crates/stilyagi-pyext/Cargo.toml
BUILD_JOBS ?=

# The development build standard: the parallel rustc frontend and, on Linux,
# the mold linker. `.cargo/config.toml` supplies both to a bare `cargo`, but
# any `RUSTFLAGS` in the environment displaces that file's `rustflags` outright
# (Cargo selects one source and never merges them), so every recipe that
# assigns `RUSTFLAGS` restates the standard. A recipe that assigned only
# `-D warnings` would stay green while silently building without it.
# tests/test_build_standard_config.py holds these values equal to the file's.
STANDARD_THREADS_FLAG ?= -Zthreads=8
STANDARD_MOLD_FLAG ?= -Clink-arg=-fuse-ld=mold
BUILD_HOST_OS := $(shell uname -s)
STANDARD_RUSTFLAGS = $(STANDARD_THREADS_FLAG)$(if $(filter Linux,$(BUILD_HOST_OS)), $(STANDARD_MOLD_FLAG))
# Gate routes (check, clippy, doc, test): the warnings policy plus the standard.
# Extend with RUST_FLAGS_EXTRA; overriding RUST_FLAGS replaces the whole set.
RUST_FLAGS_EXTRA ?=
RUST_FLAGS ?= -D warnings $(STANDARD_RUSTFLAGS) $(RUST_FLAGS_EXTRA)
RUSTDOC_FLAGS_EXTRA ?=
RUSTDOC_FLAGS ?= --cfg docsrs -D warnings $(RUSTDOC_FLAGS_EXTRA)
# Development builds without a warnings policy (`maturin develop`).
DEBUG_RUST_FLAGS ?= $(STANDARD_RUSTFLAGS)
# Release and packaging routes name `RUSTFLAGS` so the configuration's
# development flags are displaced, and keep whatever the caller exported (CI's
# `-D warnings`).
RELEASE_RUST_FLAGS = $${RUSTFLAGS-}
# Whitaker/Dylint runs on its installer-managed toolchain and takes none of the
# development flags.
WHITAKER_RUST_FLAGS ?= -D warnings
CARGO_FLAGS ?= --manifest-path $(WORKSPACE_MANIFEST) --workspace --all-targets --all-features
CLIPPY_FLAGS ?= $(CARGO_FLAGS) -- -D warnings
DOC_FLAGS ?= --manifest-path $(WORKSPACE_MANIFEST) --workspace --all-features --no-deps
UV ?= $(shell command -v uv 2>/dev/null || printf '%s/.local/bin/uv' "$$HOME")
UV_ENV = UV_CACHE_DIR=.uv-cache UV_TOOL_DIR=.uv-tools

# The CV-005 CodeScene contracts live in shared-actions and run from a full
# commit, so a fix is a pin bump. `.github/cv005.toml` holds this repository's
# only parameters.
CV005_CONTRACTS_REF ?= 56b5ee0bdce16f04c9dab3a401be5a5fdedacd11
CV005_CONTRACTS = $(UV_ENV) $(UV) tool run --python 3.13 \
	--from 'git+https://github.com/leynos/shared-actions@$(CV005_CONTRACTS_REF)\#subdirectory=packages/cv005-contracts' \
	cv005-contracts

UV_RUN = $(UV_ENV) $(UV) run --group dev
# Pylint runs on CPython at the project's 3.14 baseline: the source uses 3.14
# syntax (PEP 758 unparenthesized `except` lists) that no managed PyPy parses.
PYLINT_PYTHON ?= 3.14
PYLINT_VERSION ?= 4.0.9
# The gateway covers every Python tree the repository runs, not just the
# package: `make lint` and `make typecheck` both read the same roots, so a
# lint that skipped `scripts/` would leave the gate's own modules unchecked.
PYLINT_TARGETS ?= python/stilyagi tests scripts
DF12_PYTHON ?= 3.14
PYLINT = $(UV_ENV) $(UV) tool run --managed-python --python $(PYLINT_PYTHON) \
	--from 'pylint==$(PYLINT_VERSION)' pylint --load-plugins=
DF12_PYLINT_MESSAGES = R9101,C9102,R9103,R9104,C9105,C9106,C9107,R9108,R9109,R9110,R9111,R9112,C9112
DF12_PYLINT = $(UV_RUN) --python $(DF12_PYTHON) pylint \
	--disable=all --load-plugins=df12_python_lints \
	--enable=$(DF12_PYLINT_MESSAGES)
AMBRLEAKS_TARGETS ?= tests scripts
AMBRLEAKS = $(UV_RUN) --python $(DF12_PYTHON) ambrleaks
# The gates are the installed df12-skylos and df12-duplication commands. The
# `skylos` extra carries the one Skylos pin, and Skylos parses source with its
# own runtime AST, so its tool environment runs Python 3.14. `[tool.nose]
# version` is the only detector pin; the duplication command verifies the
# download against the digest table shipped in the package.
DF12_GATES_SHA = 53468d808fb322146f084bc282a83d934c62ebc5
DF12_GATES = git+https://github.com/leynos/df12-python-lints.git@$(DF12_GATES_SHA)
SKYLOS = $(UV_ENV) $(UV) tool run --python 3.14 --from \
	'df12-python-lints[skylos] @ $(DF12_GATES)' df12-skylos
DUPLICATION = $(UV_ENV) $(UV) tool run --from \
	'df12-python-lints[duplication] @ $(DF12_GATES)' df12-duplication
INTERROGATE ?= $(UV_RUN) interrogate
INTERROGATE_TARGETS ?= python/stilyagi tests scripts
# Level 2 prints a MISSED row for each undocumented definition. The recipe fails
# on such a row, because the rounded percentage can pass a lone gap.
INTERROGATE_FLAGS ?= -vv --fail-under 100
# CI supplies the same pin and the contract test keeps these declarations aligned.
RUFF_VERSION ?= 0.16.4
RUFF = env $(UV_ENV) $(UV) tool run ruff@$(RUFF_VERSION)
TY_VERSION ?= 0.0.74
TY = env $(UV_ENV) $(UV) tool run ty@$(TY_VERSION)
# The checker resolves imports from the project environment and `scripts/` on
# the search path.
TY_EXTRA_PATHS ?= --extra-search-path scripts
# Single source of truth for the spelling gate; CI consumes it through the
# markdownlint target, so the Makefile and CI cannot drift apart.
TYPOS_CONFIG_BUILDER_VERSION ?= v0.1.3
TYPOS_CONFIG_BUILDER = $(UV_ENV) $(UV) tool run --python 3.14 --from \
	"git+https://github.com/leynos/typos-config-builder.git@$(TYPOS_CONFIG_BUILDER_VERSION)" \
	typos-config-builder
# `find` descends into `.git`, where a remote branch whose name ends in `.md`
# appears as `refs/remotes/origin/<name>` and would be linted as Markdown. The
# ignore below and the matching `.git/**` entry in `.markdownlint-cli2.jsonc`
# keep both `make markdownlint` and the CI glob honest.
MD_FILES_FIND = find . -type f -name '*.md' -not -path './.git/*' -not -path './.venv/*' -not -path './.venv-release-smoke/*' -not -path './.uv-cache/*' -not -path './.uv-tools/*' -not -path './.vtcode/*' -not -path './target/*' -not -path './crates/stilyagi-pyext/target/*' -print0
CARGO_BUILD_ENV ?= PYO3_USE_ABI3_FORWARD_COMPATIBILITY=0
TEST_FLAGS ?= --manifest-path $(WORKSPACE_MANIFEST) --workspace --all-features
# Modules whose docstring examples are executed. The library and the test
# support package both document helpers with examples, and an example nothing
# runs is prose that can go untrue. tests/test_doctest_collection.py fails when
# a module carrying an example is not covered here.
PY_DOCTEST_PATHS ?= python/stilyagi tests/support
RESOLVE_VENV_PYTHON = VENV_PYTHON=".venv/bin/python"; if [ ! -x "$$VENV_PYTHON" ]; then VENV_PYTHON=".venv/Scripts/python.exe"; fi

.PHONY: help all interrogate clean build build-release lint lint-clippy lint-whitaker fmt check-fmt \
        markdownlint nixie spelling test test-ci test-doc test-quick \
        typecheck tools skylos skylos-allow \
        duplication duplication-allow \
        tools-check tools-docs tools-lint install-build-tools check-build-tools \
        release release-artefact smoke smoke-release test-workflow-contracts \
        update-snapshots

.DEFAULT_GOAL := all

test-workflow-contracts: ## Check the CV-005 CodeScene workflow contracts
	$(CV005_CONTRACTS) check --repository .

all: test-workflow-contracts ## Run commit gates
	$(MAKE) check-fmt
	$(MAKE) typecheck
	$(MAKE) lint
	$(MAKE) test
	$(MAKE) markdownlint
	$(MAKE) nixie

# `uv sync` installs the project through maturin's PEP 517 editable build, a
# compile like any other under the standard, so it restates the development
# flags and runs after the preflight (order-only: a stale preflight never forces
# a rebuild). `build` then replaces the install with a dev-profile
# `maturin develop`. `smoke-release` depends on this target for its base
# interpreter, so `make release` reaches the preflight through it, and the CI
# job that runs it installs the build tools; the wheel itself is built by
# `release-artefact`, which takes the release flags.
.venv: pyproject.toml uv.lock $(WORKSPACE_MANIFEST) Cargo.lock | check-build-tools
	UV_VENV_CLEAR=1 $(UV_ENV) $(UV) venv
	RUSTFLAGS="$(DEBUG_RUST_FLAGS)" $(CARGO_BUILD_ENV) $(UV_ENV) $(UV) sync --group dev

build: check-build-tools .venv ## Build dev artefact and install into venv
	RUSTFLAGS="$(DEBUG_RUST_FLAGS)" $(CARGO_BUILD_ENV) $(UV_RUN) maturin develop --manifest-path $(PYEXT_MANIFEST)
	$(MAKE) smoke

release: release-artefact smoke-release ## Build and smoke-test the release artefact

release-artefact: ## Build the release artefact
	rm -rf dist
	RUSTFLAGS="$(RELEASE_RUST_FLAGS)" $(CARGO_BUILD_ENV) $(UV_RUN) maturin build --release --manifest-path $(PYEXT_MANIFEST) --out dist

build-release: release ## Backward-compatible alias for release

smoke: .venv ## Smoke-test the development install through the Rust bridge
	$(RESOLVE_VENV_PYTHON); \
	"$$VENV_PYTHON" -m stilyagi.smoke

smoke-release: .venv release-artefact ## Smoke-test the release wheel through the Rust bridge
	rm -rf .venv-release-smoke
	$(RESOLVE_VENV_PYTHON); \
	"$$VENV_PYTHON" -m venv .venv-release-smoke
	release_python=".venv-release-smoke/bin/python"; \
	if [ ! -x "$$release_python" ]; then release_python=".venv-release-smoke/Scripts/python.exe"; fi; \
	"$$release_python" -m pip install --no-index --find-links dist stilyagi
	release_python="$(CURDIR)/.venv-release-smoke/bin/python"; \
	if [ ! -x "$$release_python" ]; then release_python="$(CURDIR)/.venv-release-smoke/Scripts/python.exe"; fi; \
	release_tmp="$$("$$release_python" -c 'import pathlib, tempfile; print(pathlib.Path(tempfile.gettempdir()).as_posix())')"; \
	cd "$$release_tmp" && "$$release_python" -m stilyagi.smoke

clean: ## Remove build artefacts
	$(CARGO) clean --manifest-path $(WORKSPACE_MANIFEST)
	rm -rf build dist *.egg-info \
	  .mypy_cache .pytest_cache .coverage coverage.* \
	  lcov.info htmlcov .venv .venv-release-smoke
	find . -type d -name '__pycache__' -print0 | xargs -0 -r rm -rf
	find . -type f -name '*.log' -not -path './crates/stilyagi-pyext/target/*' -delete

define ensure_tool
$(if $(shell command -v $(1) >/dev/null 2>&1 && echo y),,\
$(error $(1) is required but not installed))
endef

tools:
	$(call ensure_tool,$(MDTABLEFIX))
	$(call ensure_tool,$(MDLINT))
	$(MAKE) tools-check

tools-check:
	$(call ensure_tool,$(CARGO))
	$(call ensure_tool,rustfmt)
	$(call ensure_tool,uv)

tools-docs:
	$(call ensure_tool,$(NIXIE))
	$(call ensure_tool,uv)

tools-lint: tools-check
	$(call ensure_tool,$(WHITAKER))

# The preflight for every route that compiles under the development standard.
# It fails with an installation hint instead of an opaque linker error, and it
# is an explicit prerequisite of `build`, `typecheck`, `lint`, `test`,
# `test-doc`, `test-ci` and `test-quick`. Release and packaging routes do not
# reach it: they displace the standard and need neither tool. A job that runs
# the suite through a route that reaches it must run `install-build-tools`
# first, whether or not its own compiler flags use mold (coverage excludes
# mold but still executes tests that drive these targets); see
# tests/test_build_tools_wiring.py. Injectable so tests can shim it.
BUILD_TOOLS_SCRIPT ?= scripts/build_tools.py
INSTALL_BUILD_TOOLS ?= $(UV_ENV) $(UV) run --script $(BUILD_TOOLS_SCRIPT) install
CHECK_BUILD_TOOLS ?= $(UV_ENV) $(UV) run --script $(BUILD_TOOLS_SCRIPT) check

install-build-tools: ## Install the pinned mold and nightly toolchain
	$(INSTALL_BUILD_TOOLS)

check-build-tools: ## Verify the pinned mold and nightly toolchain are usable
	$(CHECK_BUILD_TOOLS)

fmt: tools ## Format sources
	$(RUFF) format
	$(RUFF) check --select I --fix
	$(MDTABLEFIX) --in-place $(MDTABLEFIX_SELECT) $(MDTABLEFIX_RULES)
	$(MDLINT) --fix "**/*.md"
	$(CARGO) fmt --manifest-path $(WORKSPACE_MANIFEST) --all

check-fmt: tools-check ## Verify formatting
	$(RUFF) format --check
	$(CARGO) fmt --manifest-path $(WORKSPACE_MANIFEST) --all -- --check
	$(MDTABLEFIX) --check $(MDTABLEFIX_SELECT) $(MDTABLEFIX_RULES)

lint: lint-clippy lint-whitaker yamllint actionlint ## Run linters, including the Whitaker Dylint suite

interrogate: ## Enforce complete Python docstring coverage
	@report="$$($(INTERROGATE) $(INTERROGATE_FLAGS) $(INTERROGATE_TARGETS))"; \
	  status=$$?; \
	  printf '%s\n' "$$report"; \
	  test "$$status" -eq 0 || exit "$$status"; \
	  if printf '%s\n' "$$report" | grep -q '| *MISSED *|'; then \
	    printf '%s\n' 'interrogate: undocumented definitions remain; see the MISSED rows above' >&2; \
	    exit 1; \
	  fi

lint-clippy: check-build-tools tools-lint skylos duplication ## Run the Python and Cargo lint stages
	$(RUFF) check
	$(MAKE) interrogate
	$(PYLINT) $(PYLINT_TARGETS)
	$(DF12_PYLINT) $(PYLINT_TARGETS)
	$(AMBRLEAKS) $(AMBRLEAKS_TARGETS)
	RUSTDOCFLAGS="$(RUSTDOC_FLAGS)" RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) doc $(DOC_FLAGS)
	RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) clippy $(CLIPPY_FLAGS)

lint-whitaker: lint-clippy ## Run the Whitaker Dylint suite after the Clippy stage
	RUSTFLAGS="$(WHITAKER_RUST_FLAGS)" $(CARGO_BUILD_ENV) $(WHITAKER) $(WHITAKER_LIBRARIES) -- $(CARGO_FLAGS)

skylos: ## Detect dead production code
	$(SKYLOS) check --repository .

duplication: ## Run the blocking code-duplication gate
	$(DUPLICATION) install
	$(DUPLICATION) check

# Accept FIRST/SECOND/REASON only from the make command line. `NAME` is
# ambient under WSL, which injects the hostname there, so this interface avoids
# it. `SECOND` may repeat, so it stays ambient-readable below rather than being
# restricted here.
duplication_allow_value = $(if $(filter command line,$(origin $(1))),$(value $(1)))

duplication-allow: export DUPLICATION_FIRST = $(call duplication_allow_value,FIRST)
duplication-allow: export DUPLICATION_SECOND = $(call duplication_allow_value,SECOND)
duplication-allow: export DUPLICATION_REASON = $(call duplication_allow_value,REASON)
duplication-allow: ## Record one reasoned duplication exception
	@case "$${DUPLICATION_FIRST}" in *[![:space:]]*) ;; *) printf "Error: FIRST is required (path[::name])\\n" >&2; exit 2;; esac
	@case "$${DUPLICATION_REASON}" in *[![:space:]]*) ;; *) printf "Error: REASON is required for a duplication exception\\n" >&2; exit 2;; esac
	@$(DUPLICATION) install
	@set -f; \
	set -- --first "$${DUPLICATION_FIRST}" --reason "$${DUPLICATION_REASON}"; \
	for key in $${DUPLICATION_SECOND}; do \
	  set -- "$$@" --second "$${key}"; \
	done; \
	$(DUPLICATION) allow "$$@"

skylos-allow: export SKYLOS_SYMBOL = $(value SYMBOL)
skylos-allow: export SKYLOS_REASON = $(value REASON)
skylos-allow: ## Document one named Skylos exception (SYMBOL=name REASON=text)
	$(SKYLOS) allow --repository . --symbol="$${SKYLOS_SYMBOL}" --reason="$${SKYLOS_REASON}"

typecheck: check-build-tools build tools-check ## Run typechecking
	RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) check $(CARGO_FLAGS)
	$(TY) --version
	$(TY) check --python .venv $(TY_EXTRA_PATHS)

markdownlint: tools-docs spelling ## Lint Markdown files and enforce en-GB-oxendict spelling
	$(call ensure_tool,$(MDLINT))
	$(MD_FILES_FIND) | xargs -0 $(MDLINT)

spelling: ## Enforce en-GB-oxendict spelling in every tracked file
	$(TYPOS_CONFIG_BUILDER) gate --repository . --scope all

nixie: tools-docs ## Validate Mermaid diagrams
	$(MD_FILES_FIND) | xargs -0 $(NIXIE) --renderer merman

test: check-build-tools build tools-lint ## Run tests (nextest if available, otherwise cargo test)
	$(CARGO) fmt --manifest-path $(WORKSPACE_MANIFEST) --all -- --check
	RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) clippy $(CLIPPY_FLAGS)
	# The nextest profile fetches through its setup script; the cargo test
	# fallback has none, so fetch the locked dependencies here, and stop on failure.
	$(CARGO) fetch --locked --manifest-path $(WORKSPACE_MANIFEST)
	@if $(CARGO) nextest --version >/dev/null 2>&1; then \
		RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) nextest run --profile default --no-tests pass $(TEST_FLAGS) $(BUILD_JOBS); \
	else \
		echo "cargo-nextest not installed, falling back to cargo test"; \
		RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) test $(TEST_FLAGS) $(BUILD_JOBS); \
	fi
	RUSTDOCFLAGS="$(RUSTDOC_FLAGS)" RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) test $(TEST_FLAGS) --doc $(BUILD_JOBS)
	# Run pytest through the venv interpreter so the maturin-developed extension
	# remains installed instead of being replaced by the uv_build wheel.
	$(RESOLVE_VENV_PYTHON); \
	"$$VENV_PYTHON" -m pytest -v -n auto && \
	"$$VENV_PYTHON" -m pytest -v --doctest-modules $(PY_DOCTEST_PATHS)

# The docstring examples alone, Rust and Python. CI runs this instead of
# `test`: the coverage run already executes both suites under the same
# selection, and `check-fmt` and `lint` already run the format check and
# Clippy, so the doctests are the only part of `test` nothing else runs. See
# tests/test_suite_runs_once.py. The Python doctests run serial: they are a few
# seconds beside the Rust doctests (18 to 32 s together in CI), so xdist's worker
# start-up would cost more than it saves.
test-doc: check-build-tools build ## Run the Rust and Python docstring examples
	RUSTDOCFLAGS="$(RUSTDOC_FLAGS)" RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) test $(TEST_FLAGS) --doc $(BUILD_JOBS)
	$(RESOLVE_VENV_PYTHON); \
	"$$VENV_PYTHON" -m pytest -v --doctest-modules $(PY_DOCTEST_PATHS)

test-ci: check-build-tools build tools-lint ## Run Rust tests with the CI nextest profile
	RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) nextest run --profile ci --no-tests pass $(TEST_FLAGS) $(BUILD_JOBS)
	RUSTDOCFLAGS="$(RUSTDOC_FLAGS)" RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) test $(TEST_FLAGS) --doc $(BUILD_JOBS)

test-quick: check-build-tools build tools-lint ## Run Rust library tests only with nextest
	RUSTFLAGS="$(RUST_FLAGS)" $(CARGO_BUILD_ENV) $(CARGO) nextest run --profile default --no-tests pass --lib $(TEST_FLAGS) $(BUILD_JOBS)

# Rewrite insta snapshots for the crates that pin Display spellings and bridge
# payload shapes. Deliberately absent from `test` and CI: a mismatch there must
# fail, never silently accept the new value. Locally insta writes a `.snap.new`
# file to review; under CI it writes none, so read the assertion diff from the
# failing test's log instead.
# See "Snapshot and round-trip helper workflow" in docs/developers-guide.md.
update-snapshots: ## Regenerate insta snapshots for review
	INSTA_UPDATE=always $(CARGO_BUILD_ENV) $(CARGO) test -p stilyagi-extract -p stilyagi-pyext

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?##' $(MAKEFILE_LIST) | \
	awk 'BEGIN {FS=":"; printf "Available targets:\n"} {printf "  %-20s %s\n", $$1, $$2}'

YAMLLINT ?= yamllint
ACTIONLINT ?= actionlint

.PHONY: yamllint actionlint

# yamllint reads `.yamllint.yml`, which extends `.yamllint-estate.yml`, and
# resolves that path against the current directory, so run it from the root.
yamllint: SHELL := bash
yamllint: .SHELLFLAGS := -eo pipefail -c
yamllint: ## Lint every tracked YAML file strictly
	git ls-files -z '*.yml' '*.yaml' | xargs -0 -r $(YAMLLINT) --strict --

actionlint: ## Lint the GitHub Actions workflows (and their shell scripts when ShellCheck is on PATH)
	$(ACTIONLINT)

CONCORDAT ?= concordat

.PHONY: concordat-audit

# Concordat is the estate's policy engine, not a dependency of this repository,
# so it cannot be part of `make lint`: a gate that skipped when the tool was
# absent would report compliance it never established. This target fails when
# the command is missing, so an invocation either runs the audit or says why it
# could not. `dependency-family-contracts` is the package that reads the
# `.concordat` surface declaration and the Dependabot groups; see ADR 0016.
concordat-audit: ## Audit the checkout against the estate's dependency-family rule
	@command -v $(CONCORDAT) >/dev/null 2>&1 || { \
		echo "concordat-not-installed: install $(CONCORDAT) to run the estate audit" >&2; \
		exit 1; \
	}
	$(CONCORDAT) artefact rule run dependency-family-contracts --repo . --format json
