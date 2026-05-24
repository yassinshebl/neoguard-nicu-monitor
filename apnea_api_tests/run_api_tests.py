"""
Live API test runner for the Neonatal Apnea Prediction API.

Usage:
  1) Start the API from the Apnea Codes folder:
       uvicorn app:app --reload
  2) In another terminal:
       python run_api_tests.py --base-url http://127.0.0.1:8000
"""

import argparse
import sys
import requests
from payloads import SCENARIOS, INVALID_TYPE, IMPOSSIBLE_NEGATIVE_VALUES

EXPECTED_SUCCESS_KEYS = {
    "prediction",
    "probability",
    "status",
    "action",
    "threshold_used",
    "features_submitted",
}


def assert_true(condition, message):
    if not condition:
        raise AssertionError(message)


def post_json(base_url, path, payload):
    return requests.post(f"{base_url}{path}", json=payload, timeout=20)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    base_url = args.base_url.rstrip("/")

    print(f"Testing API at: {base_url}\n")

    # Health check
    health = requests.get(f"{base_url}/health", timeout=10)
    assert_true(health.status_code == 200, f"/health expected 200, got {health.status_code}: {health.text}")
    health_json = health.json()
    assert_true(health_json.get("model_loaded") is True, f"Model is not loaded: {health_json}")
    print("PASS /health")

    # Model info
    model_info = requests.get(f"{base_url}/model-info", timeout=10)
    assert_true(model_info.status_code == 200, f"/model-info expected 200, got {model_info.status_code}: {model_info.text}")
    info = model_info.json()
    assert_true(info.get("features_count") == 39, f"Expected 39 features, got {info.get('features_count')}")
    assert_true(abs(float(info.get("threshold")) - 0.3) < 1e-9, f"Expected threshold 0.3, got {info.get('threshold')}")
    print(f"PASS /model-info algorithm={info.get('algorithm')} variant={info.get('variant')} threshold={info.get('threshold')}\n")

    probabilities = {}

    for name, payload in SCENARIOS.items():
        res = post_json(base_url, "/predict", payload)
        assert_true(res.status_code == 200, f"{name}: expected 200, got {res.status_code}: {res.text}")
        body = res.json()
        missing_keys = EXPECTED_SUCCESS_KEYS - set(body.keys())
        assert_true(not missing_keys, f"{name}: missing response keys: {missing_keys}. Body={body}")
        prob = float(body["probability"])
        assert_true(0.0 <= prob <= 1.0, f"{name}: probability out of range: {prob}")
        assert_true(isinstance(body["features_submitted"], list), f"{name}: features_submitted should be a list")
        probabilities[name] = prob
        print(f"PASS {name:17s} prob={prob:.3f} prediction={body['prediction']:11s} status={body['status']}")

    print("\nBehavior checks:")
    assert_true(probabilities["moderate_apnea"] > probabilities["normal"], "moderate_apnea should be riskier than normal")
    print("PASS moderate_apnea probability > normal probability")

    if probabilities["critical_apnea"] < probabilities["moderate_apnea"]:
        print(
            "WARNING critical_apnea probability is lower than moderate_apnea. "
            "The API is technically working, but this is a model-behavior concern to review."
        )
    else:
        print("PASS critical_apnea probability >= moderate_apnea probability")

    # Empty body should be rejected by custom code
    empty = post_json(base_url, "/predict", {})
    assert_true(empty.status_code == 400, f"empty body expected 400, got {empty.status_code}: {empty.text}")
    print("PASS empty JSON returns 400")

    # Invalid type should be rejected by FastAPI/Pydantic
    invalid = post_json(base_url, "/predict", INVALID_TYPE)
    assert_true(invalid.status_code == 422, f"invalid type expected 422, got {invalid.status_code}: {invalid.text}")
    print("PASS invalid type returns 422")

    # Current app.py does NOT validate physiological ranges, so this may return 200.
    # This is intentionally a warning test, not a hard failure.
    negative = post_json(base_url, "/predict", IMPOSSIBLE_NEGATIVE_VALUES)
    if negative.status_code == 200:
        print("WARNING impossible negative physiological values were accepted. Add Field(ge=..., le=...) validators if you want strict medical input validation.")
    else:
        print(f"PASS impossible negative values rejected with status {negative.status_code}")

    print("\nAll hard tests passed.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"\nFAILED: {exc}", file=sys.stderr)
        raise SystemExit(1)
