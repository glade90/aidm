# Vendored Three.js (GeoViewer renderer)

AIDM-DES-018.2.2 — the only third-party code the browser app loads.

| Item | Value |
| --- | --- |
| Package | `three` 0.170.0 (npm) — file `build/three.module.min.js`, byte-for-byte unmodified |
| Licence | MIT, copied unchanged to `LICENSE` in this folder |
| Source archive | `https://registry.npmjs.org/three/-/three-0.170.0.tgz` |
| Archive SHA-1 | `6087f97aab79e9e9312f9c89fcef6808642dfbb7` (equal to the registry's `dist.shasum`) |
| Archive SHA-256 | `4a608a355dcaba72e0e5383cdc814303f5b6060b43c238cdf6932dceb699238d` |
| `three.module.min.js` SHA-256 | `08fd7545d13d2c7fb65ab691530a802dafefd638596501854f267d0fb13c39e7` (691,648 bytes) |
| `LICENSE` SHA-256 | `4c40a1ef62450b857c3b2aaf294936304cd552d965fbcd9d32d4c5bcf4ba4454` |

## Why it is vendored, and why this version

- The app's Content-Security-Policy is `script-src 'self'`, so a CDN script is blocked by design. The page
  also has to work offline, with no build step.
- r170 is the last release whose module build is a single file. Later releases split the core into
  `three.core.js` plus `three.module.js`, which would mean vendoring several files and an import map.
- Nothing in AIDM imports Three.js except `aidm/web/static/geoviewer/scene.mjs`, which loads it lazily when a
  battle with positions starts. The rest of the viewer (model, camera, labels, overlay) is plain JavaScript,
  so a failed load leaves the roster and relationship text working.

## Integrity

`.gitattributes` marks `aidm/web/static/vendor/**` as `-text`, so Git never rewrites line endings on
Windows. `aidm/web/test/test_web_geoviewer.py` recomputes the hashes above on every test run: any edit to
these files, even whitespace, fails the build until this README and the test are updated deliberately.

## Upgrading

1. Download the new tarball, check its SHA-1 against `npm view three@<version> dist.shasum`.
2. Copy `build/three.module.min.js` and `LICENSE` from the package without editing them.
3. Update the table above and the hashes in `test_web_geoviewer.py`.
4. Re-run `python -m aidm.test_runner`, the Node tests and the GeoViewer browser tests, then compare screenshots.
5. From r171 on, the build needs `three.core.js` beside it; confirm the CSP and the static mount still serve it.
