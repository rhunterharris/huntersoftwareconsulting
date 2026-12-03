# AGENTS.md
Static Hugo site for huntersoftwareconsulting.com (Hugo Extended 0.154.4 in CI). Project layouts/CSS own presentation; vendored themes stay untouched. See README.md.

Build and check: `git submodule update --init --recursive && hugo --gc --minify && python3 scripts/check_site.py public`
Tooling tests: `python3 -m unittest discover -s tests -p 'test_*.py' -v`. Never commit `public/`.

`origin/main` deploys to GitHub Pages via `.github/workflows/hugo.yml`.
- Internal CI, tooling, and agent-guide changes may land directly on `main` after Stage 3 review. Verify that the live site returns HTTP 200 through rollout.
- Get Hunter's approval before you deploy content or layout changes.

> Hunter, 2026-12-02: "Hunter Software Consulting - we can push internal tooling changes.  Just make sure the site stays up."

Rule fence:
> Owner, 2026-11-29: *"No agent may add a 'never / must not' rule, disable an existing working tool or workflow lane, reclassify agent work as 'owner-only', introduce a new mandatory ceremony/gate/token, or withdraw an owner question via 'agent's reading' without quoting Hunter's exact words and date."*
