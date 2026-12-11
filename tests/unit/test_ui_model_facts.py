"""UI model choices come from registry metadata, not a hard-coded list."""

from pathlib import Path

from adaptive_traffic.ui._facts import (
    REPO_ROOT,
    get_default_registry,
    get_model_facts,
    list_registry_models,
)


def test_registry_models_are_discovered_from_metadata():
    choices = list_registry_models()
    assert "india-yolov8n-final" in choices
    for path in choices.values():
        assert (REPO_ROOT / path / "metadata.json").is_file()


def test_default_registry_is_a_discovered_choice():
    default = get_default_registry()
    assert default in list_registry_models().values()


def test_model_facts_follow_the_selected_registry():
    facts = get_model_facts("india-yolov8n-trafficcam")
    assert facts["name"] == "india-yolov8n-trafficcam"
    assert Path(facts["name"]).name == facts["name"]
