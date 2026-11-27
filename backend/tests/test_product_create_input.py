"""POST /products must accept ProductCreate input and return ProductSchema.

create_product(product: ProductSchema) uses the response schema as input:
ProductSchema.product_id is a required str and frontend sends none -> HTTP 422;
packaging_sizes lives only on ProductCreate, so sizes are dropped on create.

Run: python -m pytest backend/tests/test_product_create_input.py -v
"""

import os
import sys
from types import SimpleNamespace

sys.path.insert(
    0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
)

import backend.main as m  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None)


def test_product_create_without_product_id_succeeds(db):
    """Frontend sends name + packaging_sizes but no product_id; the create
    endpoint must generate a product id and keep packaging sizes."""
    payload = {
        "name": "Kesar Masala 500g",
        "packaging_sizes": [
            {"size_name": "500g", "weight_in_kg": 0.5, "rate": 120, "stock": 100}
        ],
    }
    created = m.create_product(payload, _req(), db)
    # product_id must have been generated, not required from caller.
    assert created.product_id, "expected an auto-generated product_id"
    assert created.name == "Kesar Masala 500g"
    assert len(created.packaging_sizes) == 1
    assert created.packaging_sizes[0].size_name == "500g"


def test_product_create_response_is_schema_valid(db):
    """Response must be ProductSchema-shaped so FastAPI serializes cleanly."""
    payload = {"name": "Jeera Powder 1kg", "packaging_sizes": []}
    created = m.create_product(payload, _req(), db)
    for field in ("id", "product_id", "name", "packaging_sizes"):
        assert hasattr(created, field), f"missing response field {field}"
