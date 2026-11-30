from app.config import get_settings
from app.providers.api_provider import ApiProvider
from app.providers.base import DataProvider
from app.providers.supplied_provider import SuppliedProvider
from app.providers.test_provider import TestProvider


def get_provider(mode: str | None = None) -> DataProvider:
    """Select an explicit mode, or use Settings.DATA_MODE when omitted."""
    selected = mode if mode is not None else get_settings().data_mode
    if selected == "test":
        return TestProvider()
    if selected == "api":
        return ApiProvider()
    if selected == "supplied":
        return SuppliedProvider()
    raise ValueError("Unknown data mode; expected api, supplied, or test.")
