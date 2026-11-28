"""Raw-material categories show in the stock list and are settable from the form.

The category lived only in the DB/import path: the stock table had no
Category column, the form had no picker, and the API served no names.

Run: python -m pytest backend/tests/test_raw_material_category.py -v
"""

import os
import sys
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import backend.main as m  # noqa: E402
from backend.app.schemas import ProductCreate  # noqa: E402


def _req():
    return SimpleNamespace(headers={}, client=None)


def test_create_and_list_categories(db):
    c = m.create_raw_material_category(
        m.RawMaterialCategoryCreate(name="Packaging"), _req(), db)
    assert c.name == "Packaging"
    rows = m.list_raw_material_categories(db)
    assert [r.name for r in rows] == ["Packaging"]


def test_duplicate_name_is_409(db):
    m.create_raw_material_category(
        m.RawMaterialCategoryCreate(name="Spices"), _req(), db)
    with pytest.raises(HTTPException) as exc:
        m.create_raw_material_category(
            m.RawMaterialCategoryCreate(name="spices"), _req(), db)
    assert exc.value.status_code == 409


def test_blank_name_is_400(db):
    with pytest.raises(HTTPException) as exc:
        m.create_raw_material_category(
            m.RawMaterialCategoryCreate(name="  "), _req(), db)
    assert exc.value.status_code == 400


def test_material_list_carries_category_name(db):
    cat = m.create_raw_material_category(
        m.RawMaterialCategoryCreate(name="Spices"), _req(), db)
    m.create_raw_material(
        m.RawMaterialCreate(material_id="RM-CAT1", name="Cat Haldi",
                            category_id=cat.id, unit="kg"),
        _req(), db,
    )
    rows = m.list_raw_materials(db)
    row = next(r for r in rows if r.material_id == "RM-CAT1")
    assert row.category_name == "Spices", row
    one = m.get_raw_material(row.id, db)
    assert one.category_name == "Spices", one


def test_stock_list_renders_category_column():
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    with open(
        os.path.join(root, "frontend", "pages", "raw-materials.html"), encoding="utf-8"
    ) as fh:
        html = fh.read()
    i = html.find("function renderRawTable")
    assert i >= 0
    body = html[i:i + 2500]
    assert "category_name" in body, "stock list still hides the category"
    assert 'id="raw-cat"' in html, "raw material form has no category picker"


def test_create_raw_material_with_related_product(db):
    prod = m.create_product(
        ProductCreate(name="Turmeric Powder", packaging_sizes=[]), _req(), db)
    mat = m.create_raw_material(
        m.RawMaterialCreate(material_id="RM-TUR", name="Turmeric",
                            unit="kg", related_product_id=prod.id),
        _req(), db,
    )
    assert mat.related_product_id == prod.id
    assert mat.related_product.name == "Turmeric Powder"

    listed = m.list_raw_materials(db)
    row = next(r for r in listed if r.material_id == "RM-TUR")
    assert row.related_product_id == prod.id


def test_create_raw_material_without_related_product(db):
    mat = m.create_raw_material(
        m.RawMaterialCreate(material_id="RM-PLAIN", name="Plain Salt",
                            unit="kg"), _req(), db,
    )
    assert mat.related_product_id is None


def test_update_raw_material_related_product(db):
    prod = m.create_product(
        ProductCreate(name="Coriander Powder", packaging_sizes=[]), _req(), db)
    mat = m.create_raw_material(
        m.RawMaterialCreate(material_id="RM-COR", name="Coriander Seed",
                            unit="kg"), _req(), db,
    )
    assert mat.related_product_id is None

    updated = m.update_raw_material(mat.id,
        m.RawMaterialUpdate(related_product_id=prod.id), _req(), db)
    assert updated.related_product_id == prod.id
    assert updated.related_product.name == "Coriander Powder"
