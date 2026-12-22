# Profile README updater maintenance

The profile README contains generated sections bounded by HTML markers:

- `stats`
- `languages`
- `activity`

The `scripts/update_readme.py` script should only replace content inside those markers and regenerate `assets/languages.svg`. Keep the surrounding profile text human-curated.

## Visual assets

- **Auto-generated:** `assets/languages.svg` is rewritten alongside `README.md` by `scripts/update_readme.py` and committed by `.github/workflows/update-readme.yml`.
- **Curated static assets:** `assets/hero.svg`, `assets/tagline.svg`, and `assets/divider.svg` are maintained manually and are not touched by the updater script.

## Local checks

```bash
python -m py_compile scripts/update_readme.py
python -m unittest discover -s tests -v
git diff --check
```

The unit tests are fully offline and verify the updater's calculations, README markers, and behavior when a generated section cannot be refreshed. To refresh the README locally, run `python scripts/update_readme.py`; this calls the public GitHub API and may be affected by rate limits or temporary failures. If an individual section fails, the updater preserves its previous text. Review `git diff -- README.md assets/languages.svg` before accepting generated output.

## Workflow safety

- The scheduled workflow uses GitHub Actions' short-lived `GITHUB_TOKEN`.
- Never place a personal access token or other secret in the script or README.
- Keep workflow permissions to the minimum required.
- Verify generated output before changing the workflow's schedule or write behavior.
- The workflow's six-hour schedule is for profile freshness, not a promise that every public event will be visible in the API response.

## Troubleshooting

If the README does not update, open the Actions run and inspect the failing step. Test the script locally with `GITHUB_TOKEN` unset to confirm public-API operation, remembering that unauthenticated API rate limits are stricter.
