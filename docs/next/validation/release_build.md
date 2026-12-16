# Local release build provenance

Install `build`, `setuptools>=77.0.3`, and `wheel` in the Python environment.
Run the following command with the full source commit SHA.

```sh
python scripts/release_build.py --git-sha <40-hex-sha> --output dist
```

The script reads the version from `src/openfreqbench/_version.py`, copies the
package and distribution inputs to a temporary tree, and adds
`openfreqbench/_build_provenance.json` there. The file records the schema,
version and lowercase SHA. The build uses `python -m build --no-isolation`
with the installed build tools. The source checkout stays unchanged.

The wheel and sdist are checked for matching package metadata, the universal
wheel tag, identical provenance bytes and matching version literals. Archive
members are read in memory without extracting or importing package code.
Only verified artifacts are copied to the output directory. Existing files
with the same names cause an error. The returned verification report contains
artifact hashes. The supplied SHA is recorded as provided after format
validation. Its correspondence to the checkout must be established by the
caller.

The unit tests construct small archives and simulate the build subprocess.
They run offline without building packages. A local build requires the listed
build tools. No publishing, signing or tag creation occurs.
