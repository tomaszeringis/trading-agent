.PHONY: install test lint api dashboard demo clean

install:
	pip install -e ".[dev]"

test:
	pytest tests/

lint:
	ruff check .
	mypy app

api:
	uvicorn app.api.main:app --reload

dashboard:
	streamlit run dashboard/app.py

demo:
	python scripts/demo.py

clean:
	rm -rf `find . -type d -name __pycache__`
	rm -rf .pytest_cache .ruff_cache .mypy_cache
