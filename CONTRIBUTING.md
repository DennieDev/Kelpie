# Contributing

Kelpie is in early development, and the design still changes often. Bug reports, questions and
ideas are welcome as issues. For anything larger than a small fix, open an issue first so we can
agree on the approach before you spend time on it.

Kelpie is maintained in my spare time, so replies are best effort. Every issue and pull request
gets read, and I try to respond as soon as I can.

Security problems are the exception: report them privately, as described in
[SECURITY.md](SECURITY.md).

## Setting up

The [Development](README.md#development) section of the README covers the requirements, running
the server and frontend, and the test suites.

## Pull requests

- Keep a pull request to one change. Unrelated fixes go in their own pull request.
- Add or update tests for what you change.
- Update the docs in `site` when you change behaviour or configuration, and the screenshots
  (`npm run screenshots` in `frontend`) when you change what they show.
- Commit messages: a short subject in the imperative (`Add stack revision model`), and a plain
  body when the reason isn't obvious.

These checks must pass, and CI runs them on every pull request:

```sh
uv run ruff check
uv run ruff format --check
uv run mypy
uv run pytest
```

For frontend changes, also run `npm test` in `frontend`.

New source files start with an SPDX header, in the comment syntax of the language:

```python
# SPDX-License-Identifier: AGPL-3.0-or-later
```

## License

Kelpie is licensed under the AGPL-3.0-or-later. By submitting a contribution, you agree that it
is licensed under the same terms.
