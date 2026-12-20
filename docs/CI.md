# CI

Add this as `.github/workflows/ci.yml` in the repository (kept here as documentation
because the publishing connector cannot write workflow files):

```yaml
name: CI
on:
  push:
    branches: [main]
  pull_request:
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
      - name: Validate OpenAPI YAML
        run: python -c "import yaml,sys; yaml.safe_load(open('docs/openapi.yaml'))" || pip install pyyaml && python -c "import yaml; yaml.safe_load(open('docs/openapi.yaml'))"
      - name: Run prototype tests
        run: python -m unittest discover -s prototype/tests -v
```
