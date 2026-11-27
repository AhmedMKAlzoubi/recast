import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


@pytest.fixture(autouse=True, scope="session")
def _quit_office_after_tests():
    yield
    import sys

    office = sys.modules.get("convertr.converters.office")
    if office is not None:
        office.close_apps()  # never leave hidden Word/Excel running after a test run


@pytest.fixture
def clean_registry():
    from convertr import registry

    routes, fins = dict(registry._ROUTES), {k: list(v) for k, v in registry._FINALIZERS.items()}
    registry._ROUTES.clear()
    registry._FINALIZERS.clear()
    yield registry
    registry._ROUTES.clear()
    registry._ROUTES.update(routes)
    registry._FINALIZERS.clear()
    registry._FINALIZERS.update(fins)
