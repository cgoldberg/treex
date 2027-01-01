// Copyright (c) 2026-2027 Corey Goldberg
// SPDX-License-Identifier: MIT

//! Native Git repository operations exposed to Python through PyO3.
//!
//! Provides Git repository discovery, ignore checks, and file status
//! information through the `gix` library.

use gix::bstr::ByteSlice;
use gix::index::entry::Mode;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

/// A file path and its optional staged and unstaged status codes.
///
/// The path is represented as raw bytes to preserve non-UTF-8 filesystem paths.
type FileStatus = (Vec<u8>, Option<String>, Option<String>);

/// A native Git repository wrapper exposed to Python.
///
/// Holds a discovered Git repository and its worktree exclusion stack,
/// allowing efficient ignore checks and status queries.
#[pyclass(unsendable)]
struct NativeGitRepository {
    repo: gix::Repository,
    stack: gix::worktree::Stack,
}

#[pymethods]
impl NativeGitRepository {
    /// Discovers the Git repository containing `directory` and initializes
    /// its worktree exclusion stack.
    ///
    /// Raises `RuntimeError` if repository discovery or initialization fails.
    #[new]
    fn new(directory: PathBuf) -> PyResult<Self> {
        let repo = gix::discover(&directory).map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        let index = repo
            .index_or_empty()
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        let stack = repo
            .excludes(
                &index,
                None,
                gix::worktree::stack::state::ignore::Source::WorktreeThenIdMappingIfNotSkipped,
            )
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?
            .detach();
        Ok(Self { repo, stack })
    }

    /// Returns the root directory of the repository's worktree, if available.
    #[getter]
    fn repo_root(&self) -> Option<PathBuf> {
        self.repo.workdir().map(Path::to_path_buf)
    }

    /// Checks whether multiple paths are excluded by Git ignore rules.
    ///
    /// Each input consists of a raw-byte path and a flag indicating whether
    /// the path represents a directory. Results preserve the input order,
    /// even though paths are evaluated in lexical order for cache efficiency.
    fn ignored_many(&mut self, paths: Vec<(Vec<u8>, bool)>) -> PyResult<Vec<bool>> {
        let mut results = vec![false; paths.len()];
        let mut order: Vec<usize> = (0..paths.len()).collect();
        // Visit paths in lexical order to improve stack-cache reuse.
        order.sort_unstable_by(|&a, &b| paths[a].0.cmp(&paths[b].0));
        for index in order {
            let (path, is_dir) = &paths[index];
            let mode = if *is_dir { Mode::DIR } else { Mode::FILE };
            let platform = self
                .stack
                .at_path(gix::bstr::BStr::new(path), Some(mode), &self.repo.objects)
                .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
            results[index] = platform.is_excluded();
        }
        Ok(results)
    }

    /// Returns staged and unstaged status information for tracked and untracked files.
    ///
    /// Each result contains a raw-byte relative path, an optional staged status
    /// code, and an optional unstaged status code. Files without changes are
    /// omitted from the result.
    ///
    /// Status codes follow Git conventions where possible:
    /// - `A`: added
    /// - `?`: untracked or intent-to-add
    /// - `D`: deleted
    /// - `M`: modified or type-changed
    /// - `R`: renamed or copied
    /// - `U`: merge conflict
    fn status_many(&self) -> PyResult<Vec<FileStatus>> {
        let mut statuses: BTreeMap<Vec<u8>, (Option<String>, Option<String>)> = BTreeMap::new();
        let platform = self
            .repo
            .status(gix::progress::Discard)
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?
            .untracked_files(gix::status::UntrackedFiles::Files);
        let iter = platform
            .into_iter([])
            .map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
        for item in iter {
            let item = item.map_err(|e| PyRuntimeError::new_err(e.to_string()))?;
            match item {
                gix::status::Item::IndexWorktree(item) => {
                    let status = match item.summary() {
                        Some(gix::status::index_worktree::iter::Summary::Added) => "?",
                        Some(gix::status::index_worktree::iter::Summary::Removed) => "D",
                        Some(gix::status::index_worktree::iter::Summary::Modified) => "M",
                        Some(gix::status::index_worktree::iter::Summary::Renamed) => "R",
                        Some(gix::status::index_worktree::iter::Summary::Copied) => "R",
                        Some(gix::status::index_worktree::iter::Summary::Conflict) => "U",
                        Some(gix::status::index_worktree::iter::Summary::TypeChange) => "M",
                        Some(gix::status::index_worktree::iter::Summary::IntentToAdd) => "?",
                        None => continue,
                    };
                    let path = item.rela_path().as_bytes().to_vec();
                    statuses.entry(path).or_default().1 = Some(status.to_string());
                }
                gix::status::Item::TreeIndex(change) => {
                    let status = match change {
                        gix::diff::index::ChangeRef::Addition { .. } => "A",
                        gix::diff::index::ChangeRef::Deletion { .. } => "D",
                        gix::diff::index::ChangeRef::Modification { .. } => "M",
                        gix::diff::index::ChangeRef::Rewrite { .. } => "R",
                    };
                    let path = change.location().as_bytes().to_vec();
                    statuses.entry(path).or_default().0 = Some(status.to_string());
                }
            }
        }
        Ok(statuses
            .into_iter()
            .map(|(path, (staged, unstaged))| (path, staged, unstaged))
            .collect())
    }
}

/// Registers the native Git repository wrapper with the Python extension module.
#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeGitRepository>()?;
    Ok(())
}
