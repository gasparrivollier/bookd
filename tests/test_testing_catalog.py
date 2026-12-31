import pytest

from bookd.catalog import CatalogUnavailable
from bookd.testing_catalog import StaticCatalog


def test_static_catalog_can_fail_on_purpose():
    c = StaticCatalog()
    with pytest.raises(CatalogUnavailable):
        c.search("!caido")
    assert c.search("desaparece")[0].open_library_id == "OL9W"
    assert c.get("OL9W") is None
