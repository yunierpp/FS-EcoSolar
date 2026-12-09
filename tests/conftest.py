import importlib.util

import pytest

# Los tests de Home Assistant solo se activan si el plugin esta instalado;
# los del lector funcionan solo con pymodbus y pytest.
if importlib.util.find_spec("pytest_homeassistant_custom_component"):
    pytest_plugins = ["pytest_homeassistant_custom_component"]

    @pytest.fixture(autouse=True)
    def _enable_custom(enable_custom_integrations):
        yield
