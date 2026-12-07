# Releasing

## Version preparation

1. Update the panel manifest, backend, Windows and macOS installer defaults and bootstrap receipts, download links, changelog, and citation metadata.
2. Verify the current Sammie-Roto-2 revision and update `NOTICE.md`.
3. Recheck every upstream code and model license in `THIRD_PARTY_NOTICES.md`.
4. Run contract and integration tests.
5. Complete the manual After Effects workflow in `DEVELOPMENT.md`.
6. Confirm no generated configuration, private media, logs, weights, SDK files, or compiled Adobe plug-ins are tracked.

## Build the source archive

```powershell
$env:SAMOSA_ARTIFACT_SIGNING_DLIB = "C:\path\to\Azure.CodeSigning.Dlib.dll"
powershell -ExecutionPolicy Bypass -File .\scripts\build-installer.ps1 -Version 1.5.0 -Sign
Get-AuthenticodeSignature .\dist\installer\Samosa-Setup-1.5.0.exe
```

Run on macOS:

```bash
./scripts/build-macos-installer.sh 1.5.0
```

The Apple Silicon installer can also be built by dispatching `macos-installer.yml` from `main` with `source_ref` set to the release tag. The workflow runs the current packager against that tagged payload and checks Apple Silicon runtime resolution even on an Intel runner. CI artifacts are never attached automatically. Do not publish the unsigned EXE from the Windows CI job.

The Windows signing step uses the CutMind Microsoft Artifact Signing account and
public certificate profile through the active Azure CLI identity. The generated
metadata file is temporary and contains no credentials. Do not commit signing
client binaries, Azure tokens, certificates, or generated metadata.

## Publish

Create an annotated tag named `vX.Y.Z` (sign it when a project tag-signing key is configured) and push it alongside the release commit. Archive that tag with `git archive` for the source zip so only tracked release files are included. Inspect the archive before publishing. GitHub's tag archives remain the canonical corresponding source for GPL releases.

Create a GitHub release with the changelog entry, source zip, verified Windows EXE, macOS PKG, and SHA-256 files. Include the installer signing status for each platform, and state explicitly that Sammie-Roto-2 and model weights are separate downloads. Repeat the noncommercial-engine warning.

Do not upload Adobe SDK materials, checkpoint files, a configured `config.json`, or a bundled third-party Python environment.
