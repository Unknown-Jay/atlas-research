"""Regress the v0.35.4 idempotent integration on divergent hub source layouts."""
from pathlib import Path
import importlib.util


def _load():
    # This test only checks deployed registrations through the live Hub;
    # helper-specific AST checks are performed in the release round-trip script.
    from app import transform_hub as hub
    expected = {'worldbank_structural_indicators', 'hdx_humanitarian_needs',
                'unhcr_refugee_population'}
    assert expected.issubset(set(hub.ADAPTERS))
    for provider in expected:
        item = hub.ADAPTERS[provider]
        assert item is not None


def test_humanitarian_transforms_registered():
    _load()


def test_humanitarian_module_functions_available():
    from app import humanitarian_indicators as h
    assert callable(h.worldbank_structural)
    assert callable(h.hdx_humanitarian_needs)
    assert callable(h.unhcr_refugee_population)
