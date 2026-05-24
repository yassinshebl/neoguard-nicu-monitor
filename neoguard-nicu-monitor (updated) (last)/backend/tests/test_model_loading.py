import sys
from pathlib import Path

# Auto-inject parent directory to PYTHONPATH to prevent package resolution errors
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from backend.ml import model_loader

def test_model_loading_active():
    """Verify that both ML models are loaded successfully if files exist and structure is correct."""
    info = model_loader.get_models_info()
    
    # Check Apnea Model
    assert "apnea" in info
    if info["apnea"]["loaded"]:
        assert info["apnea"]["algorithm"] is not None
        assert info["apnea"]["features_count"] > 0
        assert len(info["apnea"]["required_features"]) > 0
        
    # Check Sepsis Model
    assert "sepsis" in info
    if info["sepsis"]["loaded"]:
        assert info["sepsis"]["algorithm"] is not None
        assert info["sepsis"]["features_count"] > 0
        assert len(info["sepsis"]["required_features"]) > 0


def test_missing_model_handling(monkeypatch):
    """Verify that model_loader handles missing pickle files gracefully without crashing the app."""
    from backend import config
    
    # Temporarily set config paths to non-existent files
    monkeypatch.setattr(config, "APNEA_MODEL_PATH", "non_existent_apnea_file.pkl")
    monkeypatch.setattr(config, "SEPSIS_MODEL_PATH", "non_existent_sepsis_file.pkl")
    
    # Clear singletons to force reloading
    monkeypatch.setattr(model_loader, "_apnea_bundle", None)
    monkeypatch.setattr(model_loader, "_sepsis_bundle", None)
    
    info = model_loader.get_models_info()
    assert info["apnea"]["loaded"] is False
    assert info["sepsis"]["loaded"] is False
