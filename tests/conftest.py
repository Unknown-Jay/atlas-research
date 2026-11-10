from collections import defaultdict, deque
import sys

import pytest


@pytest.fixture(autouse=True)
def isolate_public_provider_rate_limit(monkeypatch):
    """Keep each API test's in-memory request budget independent."""
    main = sys.modules.get('app.main')
    if main is not None:
        monkeypatch.setattr(main, 'CALLS', defaultdict(deque))
