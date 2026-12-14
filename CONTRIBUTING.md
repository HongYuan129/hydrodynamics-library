# Add a reference

**Choose a folder → upload the PDF → save. The catalogue updates automatically.**

1. Sign in to GitHub. You need collaborator access to upload directly.
2. Open the appropriate category, then **references → theory** or **experiments**.
3. Click **Add file → Upload files**, select the paper PDF, and click **Commit changes** to save it to `main`.
4. Wait for [Update references](https://github.com/HongYuan129/hydrodynamics-library/actions/workflows/update-references.yml) to finish, then refresh the paper list.

The workflow checks the paper’s DOI/arXiv metadata, names the PDF after its title, and adds the **Open PDF**, **Original source**, and bibliography entries. It also updates the paper count. You do not need to edit these files yourself.

Choose the scientific category yourself. To list a paper in another relevant category, upload the same PDF there; its citation is reused. Use published papers or research preprints. Keep private notes and annotations in the private research repository.

## If a paper needs attention

An unreadable or unidentified PDF stays unchanged. The workflow summary explains the problem; it does not invent a citation or summary.

For an identification problem, open **Update references → Run workflow**, enter the PDF’s repository path and its DOI or arXiv identifier, and run it again. For a temporary connection error, leave both fields empty to retry. You can also ask the library maintainer to handle it.

GitHub browser uploads are limited to **25 MiB per file**. [GitHub upload help](https://docs.github.com/en/repositories/working-with-files/managing-files/adding-a-file-to-a-repository)

[Back to the library](README.md)
