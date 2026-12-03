deactivate || true
pip install pre-commit uv
uv sync
pre-commit autoupdate
pre-commit install
