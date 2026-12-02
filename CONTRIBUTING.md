# Contributing

Use Python 3.10 or later and run the tests from the repository root.

```sh
python -m venv .venv
```

Activate the virtual environment, then install the package and run the tests.

```sh
python -m pip install -e . -r requirements-test.txt
python -m pytest -q
```

Keep the scanner's runtime dependencies empty. Add a small, inert Luau fixture or a focused test when changing a rule, parser, or CLI behavior. Keep sample bindings separate from live game assets.

Build distributions locally with `python -m build` after installing the development requirements. Use [SECURITY.md](SECURITY.md) for private vulnerability reports.
