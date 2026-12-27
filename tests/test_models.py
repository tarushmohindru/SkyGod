import pytest

from skygod import models
from skygod.models import request

HAIKU, SONNET, OPUS, FABLE = models.MODELS


@pytest.mark.parametrize("text", [
    "Change the model", "I want to change the model", "Can you switch to another model?",
    "open the model selector", "change the effort", "change the model and effort"])
def test_requests_that_open_the_selector(text):
    assert request(text) == (None, None)


@pytest.mark.parametrize("text,wanted", [
    ("Change the model to Opus", (OPUS, None)), ("Switch to haiku.", (HAIKU, None)),
    ("change your model to Claude Sonnet 5.6", (SONNET, None)), ("Use Fable", (FABLE, None)),
    ("change it to opus please", (OPUS, None)), ("Hey Sky God, use Opus", (OPUS, None)),
    ("set the model to opus with high effort", (OPUS, "high")),
    ("switch to opus and set the effort to extra high", (OPUS, "xhigh")),
    ("set the effort to maximum", (None, "max")), ("use low effort", (None, "low"))])
def test_requests_that_name_the_choice(text, wanted):
    assert request(text) == wanted


@pytest.mark.parametrize("text", [
    "write a haiku", "open Opus", "set the volume to high", "use opus 4.1", "open the 3D model",
    "change the model name in the file to X", "change the model to gpt", "set brightness to max"])
def test_other_tasks(text):
    assert request(text) is None


def test_the_choice_is_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(models, "FILE", tmp_path / "settings.json")
    assert models.load() == models.DEFAULT
    models.save(OPUS, "max")
    assert models.load() == (OPUS, "max")
    models.FILE.write_text('{"model": "unknown", "effort": 3}')
    assert models.load() == models.DEFAULT
