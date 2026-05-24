# Neonatal Apnea Prediction API Test Scripts

These scripts test the uploaded `Apnea Codes` FastAPI project.

## Start the API

From inside the `Apnea Codes` folder:

```bash
uvicorn app:app --reload
```

The API should be available at:

```text
http://127.0.0.1:8000
```

## Option A — Run the live Python test runner

Install requests if needed:

```bash
pip install requests
```

Run:

```bash
python run_api_tests.py --base-url http://127.0.0.1:8000
```

This checks:

- `/health`
- `/model-info`
- `/predict` normal case
- `/predict` moderate apnea case
- `/predict` confirmed apnea case
- `/predict` critical apnea case
- `/predict` minimal input case
- empty JSON rejection
- invalid string type rejection
- impossible negative value behavior

## Option B — Run with pytest

Install dependencies if needed:

```bash
pip install pytest requests
```

Run:

```bash
pytest -q test_predict_api_pytest.py
```

Or with a custom URL:

```bash
API_BASE_URL=http://127.0.0.1:8000 pytest -q test_predict_api_pytest.py
```

## Option C — Import Postman collection

Import this file into Postman:

```text
Neonatal_Apnea_API_Tests.postman_collection.json
```

Then run the collection. It uses the variable:

```text
base_url = http://127.0.0.1:8000
```

## Important note

The current `app.py` accepts impossible values like negative heart rate because fields are declared as `Optional[float]` without medical range validation. The test scripts warn about this instead of failing hard.
