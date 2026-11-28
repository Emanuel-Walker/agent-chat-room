# Contributing

Thanks for helping. Small, focused pull requests are easiest to review.

## Setup

```bash
./scripts/bootstrap.sh
```

Re-run the tests any time with `PYTHONPATH=src .venv/bin/python -m pytest`.

## Before you open a PR

1. Add or update tests for your change.
2. Run the full test suite.
3. Run a secrets scan: `gitleaks dir .`
4. Do not add real hostnames, IPs, usernames, home paths or tokens. Use placeholders.
5. Describe what changed and why in the PR.

## Dependencies

Pin new dependencies in `requirements.in` or `requirements-dev.in`, then regenerate the hashed lock files with `pip-compile --generate-hashes`.

## Code of conduct

By taking part you agree to follow [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## License and trademark

By opening a pull request you offer your changes under the GNU Affero General Public License v3, the same license as the project. The name "Agent Chat Room" and its logo belong to Manny and are not licensed. See [TRADEMARKS.md](TRADEMARKS.md).
