use gix::bstr::ByteSlice;
use gix::index::entry::Mode;
use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use std::collections::BTreeMap;
use std::path::{Path, PathBuf};

type FileStatus = (Vec<u8>, Option<String>, Option<String>);

#[pyclass(unsendable)]
struct NativeGitRepository {
    repo: gix::Repository,
    stack: gix::worktree::Stack,
}

#[pymethods]
impl NativeGitRepository {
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

    #[getter]
    fn repo_root(&self) -> Option<PathBuf> {
        self.repo.workdir().map(Path::to_path_buf)
    }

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

#[pymodule]
fn _native(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_class::<NativeGitRepository>()?;
    Ok(())
}
