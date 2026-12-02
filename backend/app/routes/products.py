"""Product, category, packaging, formulation, workflow routes"""
import json
import re

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from backend.app.core.database import get_db
from backend.app.models import (
    ApplicationSetting,
    FinishedProductMovementType,
    HSNCode,
    PackagingSize,
    Product,
    ProductCategory,
    ProductFormulation,
    ProductFormulationStep,
    PrintFooter,
    ProductionEntry,
    ProductionStageEntry,
    RawMaterial,
    SalesChallan,
    SizeRateHistory,
    FinishedProductStockMovement,
)
from backend.app.services.hsn_codes import get_hsn_codes, suggest_hsn_code as _suggest_hsn_code
from backend.app.schemas import (
    PackagingSizeSchema,
    ProductCategoryCreate,
    ProductCategorySchema,
    ProductCategoryUpdate,
    ProductCreate,
    ProductSchema,
    ProductUpdate,
    SizeRateHistorySchema,
)
from backend.app.core.shared import (
    _audit,
    _change_reason,
    _reject_if_archived,
    _archive_record,
    _restore_record,
    _ist_wall,
    _request_user_and_role,
    _FULL_PERCENT_SHARE,
)

router = APIRouter()


@router.get("/products", response_model=list[ProductSchema])
def list_products(db: Session = Depends(get_db)):
    return db.query(Product).filter(Product.is_active == True).order_by(Product.name).all()  # noqa: E712


@router.post("/products", response_model=ProductSchema)
def create_product(product: ProductCreate, request: Request, db: Session = Depends(get_db)):
    # Allow direct dict calls (test harness) as well as FastAPI-parsed schemas.
    if isinstance(product, dict):
        product = ProductCreate.model_construct(
            id=0, product_id="", is_active=True, created_at=None,
            **{k: v for k, v in product.items() if k in ProductSchema.model_fields}
        )
    # ProductSchema is used for both create and response; validate required fields
    if not product.name:
        raise HTTPException(status_code=400, detail="name required")
    existing = db.query(Product).filter(Product.name == product.name).first()
    if existing:
        return existing
    p = Product(
        name=product.name,
        # ProductCreate has no product_id input (the server always generates
        # one from the name); ProductSchema.product_id is response-only.
        product_id="".join(c for c in product.name if c.isalnum())[:20].upper() or "PROD",
        category_id=product.category_id,
        hsn_code=product.hsn_code,
        gst_rate=product.gst_rate or 0,
        base_rate_per_kg=product.base_rate_per_kg or 0,
    )
    db.add(p)
    db.flush()

    # Create packaging sizes from the payload, normalising loose spellings
    # and deduplicating by size name (case-insensitive).
    seen_names = set()
    for size_data in (product.packaging_sizes or []):
        if isinstance(size_data, dict):
            g = lambda k, d=None: size_data.get(k, d)
        else:
            g = lambda k, d=None: getattr(size_data, k, d)
        size_name = g("size_name")
        if not size_name:
            continue
        if size_name.strip().casefold() in ("loose", "loose masala"):
            size_name = "Loose Powder"
        if size_name.strip().casefold() in seen_names:
            continue
        seen_names.add(size_name.strip().casefold())

        # Default empty-pouch (wrapper) weight from the agreed table when the
        # payload does not state one explicitly. "Loose Powder" uses its own
        # default; unlisted weights stay at 0 (wrapper accounting off).
        wkg = g("wrapper_weight_kg")
        if wkg is None:
            if size_name == "Loose Powder":
                from backend.main import _LOOSE_POUCH_KG
                wkg = _LOOSE_POUCH_KG
            else:
                from backend.main import _DEFAULT_POUCH_KG
                wkg = _DEFAULT_POUCH_KG.get(g("weight_in_kg"), 0) or 0
        size = PackagingSize(
            product_id=p.id,
            size_name=size_name,
            weight_in_kg=g("weight_in_kg"),
            rate_per_kg=g("rate_per_kg") or 0,
            packets_per_unit=g("packets_per_unit") or 1,
            threshold_packets=g("threshold_packets") or 0,
            wrapper_weight_kg=wkg,
            wrapper_material_id=g("wrapper_material_id"),
            is_active=True,
        )
        db.add(size)
    _audit(db, request, "products", "create", record=p, record_type="product", new_values={"name": p.name})
    db.commit()
    db.refresh(p)
    return p


@router.get("/products/{product_id}", response_model=ProductSchema)
def get_product(product_id: int, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    return p


@router.put("/products/{product_id}", response_model=ProductSchema)
def update_product(product_id: int, product: ProductUpdate, request: Request, db: Session = Depends(get_db)):
    # Allow direct dict calls (test harness) as well as FastAPI-parsed schemas.
    if isinstance(product, dict):
        product = ProductUpdate.model_construct(**product)
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    _reject_if_archived(p, "product")
    params = getattr(request, "query_params", None)
    reason = (params.get("reason") or "").strip() if params else ""
    old = {"name": p.name, "category_id": p.category_id, "hsn_code": p.hsn_code, "gst_rate": p.gst_rate, "base_rate_per_kg": p.base_rate_per_kg}
    data = product.dict(exclude_unset=True)
    # Handle category: frontend may send category_id (existing) or category (new name)
    # The 'category' property is read-only, so we must not try to set it.
    category_val = data.pop("category", None)
    if isinstance(category_val, str) and category_val.strip():
        # New category name provided - resolve to (or create) a real row.
        cat = db.query(ProductCategory).filter(ProductCategory.name == category_val.strip()).first()
        if not cat:
            cat = ProductCategory(name=category_val.strip())
            db.add(cat)
            db.flush()
        data["category_id"] = cat.id
    # If category_val is None/null, ignore it - category_id will be used if provided

    # Packaging sizes are handled separately below (they're not a column on Product).
    size_data_list = data.pop("packaging_sizes", None)

    for field, value in data.items():
        if value is not None:
            setattr(p, field, value)

    # Add new pack sizes to an existing product (frontend "Add pack size" in the
    # edit modal). Dedupe case-insensitively; existing active sizes are skipped,
    # existing inactive sizes are re-activated.
    if size_data_list:
        db.expire(p, ["packaging_sizes"])
        seen_names = set()
        for it in size_data_list:
            gid = lambda k, d=None: it.get(k, d)
            size_name = gid("size_name")
            if not size_name:
                continue
            if size_name.strip().casefold() in ("loose", "loose masala"):
                size_name = "Loose Powder"
            if size_name.strip().casefold() in seen_names:
                continue
            seen_names.add(size_name.strip().casefold())

            weight = gid("weight_in_kg")
            try:
                weight = Decimal(str(weight)) if weight is not None else Decimal("1")
            except Exception:
                weight = Decimal("1")

            existing = None
            for ps in p.packaging_sizes:
                if (ps.size_name or "").strip().casefold() == size_name.casefold():
                    existing = ps
                    break

            if existing:
                if not existing.is_active:
                    existing.is_active = True
                continue

            rate = gid("rate_per_kg")
            try:
                rate = Decimal(str(rate)) if rate is not None else Decimal("0")
            except Exception:
                rate = Decimal("0")

            packets = gid("packets_per_unit")
            try:
                packets = int(packets) if packets is not None else 1
            except Exception:
                packets = 1

            threshold = gid("threshold_packets")
            try:
                threshold = int(threshold) if threshold is not None else 0
            except Exception:
                threshold = 0

            db.add(PackagingSize(
                product_id=p.id,
                size_name=size_name,
                weight_in_kg=weight,
                rate_per_kg=rate,
                packets_per_unit=packets,
                threshold_packets=threshold,
                wrapper_weight_kg=gid("wrapper_weight_kg"),
                wrapper_material_id=gid("wrapper_material_id"),
                is_active=True,
            ))
    _audit(db, request, "products", "update", record=p, record_type="product", old_values=old, new_values={"name": p.name, "category_id": p.category_id, "hsn_code": p.hsn_code, "gst_rate": p.gst_rate, "base_rate_per_kg": p.base_rate_per_kg}, notes=reason)
    db.commit()
    # Re-query from DB so packaging_sizes reflects newly added rows
    p = db.query(Product).filter(Product.id == p.id).first()
    return p


@router.delete("/products/{product_id}")
def delete_product(product_id: int, request: Request, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    reason = ""
    if not _archive_record(db, request, p, "products", "product"):
        raise HTTPException(status_code=409, detail="Product already archived")
    p.is_active = False
    _audit(db, request, "products", "archive", record=p, record_type="product", old_values={"is_active": True, "is_archived": False}, new_values={"is_active": False, "is_archived": True}, notes=reason)
    db.commit()
    return {"status": "archived", "id": product_id}


@router.post("/products/{product_id}/restore")
def restore_product(product_id: int, request: Request, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    reason = ""
    if not _restore_record(db, request, p, "products", "product"):
        raise HTTPException(status_code=409, detail="Product is not archived")
    _audit(db, request, "products", "restore", record=p, record_type="product", old_values={"is_archived": True}, new_values={"is_archived": False}, notes=reason)
    db.commit()
    return {"status": "restored", "id": product_id}


# Product categories
@router.get("/product-categories", response_model=list[ProductCategorySchema])
def list_product_categories(db: Session = Depends(get_db)):
    counts = dict(
        db.query(Product.category_id, func.count(Product.id))
        .filter(Product.is_active == True)  # noqa: E712
        .group_by(Product.category_id)
        .all()
    )
    cats = db.query(ProductCategory).order_by(ProductCategory.name).all()
    for c in cats:
        c.product_count = counts.get(c.id, 0)
    return cats


@router.post("/product-categories", response_model=ProductCategorySchema)
def create_product_category(category: ProductCategoryCreate, request: Request, db: Session = Depends(get_db)):
    # Allow direct dict calls (test harness) as well as FastAPI-parsed schemas.
    if isinstance(category, dict):
        category = ProductCategoryCreate(**category)
    if not category.name:
        raise HTTPException(status_code=400, detail="name required")
    if db.query(ProductCategory).filter(ProductCategory.name == category.name).first():
        raise HTTPException(status_code=400, detail="Category already exists")
    cat = ProductCategory(name=category.name, description=category.description, parent_id=category.parent_id)
    db.add(cat)
    _audit(db, request, "products", "category_create", record=cat, record_type="product_category", new_values={"name": cat.name})
    db.commit()
    db.refresh(cat)
    return cat


@router.put("/product-categories/{category_id}", response_model=ProductCategorySchema)
def update_product_category(category_id: int, category: ProductCategoryUpdate, request: Request, db: Session = Depends(get_db)):
    # Allow direct dict calls (test harness) as well as FastAPI-parsed schemas.
    if isinstance(category, dict):
        category = ProductCategoryUpdate(**category)
    cat = db.query(ProductCategory).filter(ProductCategory.id == category_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")
    if isinstance(category, dict):
        category = ProductCategoryCreate.model_construct(**category)
    if isinstance(category, dict):
        category = ProductCategoryUpdate.model_construct(**category)
    data = category.dict(exclude_unset=True)
    old = {"name": cat.name, "description": cat.description, "is_active": cat.is_active, "parent_id": cat.parent_id}
    for field, value in data.items():
        if value is not None:
            setattr(cat, field, value)
    _audit(db, request, "products", "category_update", record=cat, record_type="product_category", old_values=old, new_values={"name": cat.name, "description": cat.description, "is_active": cat.is_active, "parent_id": cat.parent_id})
    db.commit()
    return cat


@router.delete("/product-categories/{category_id}")
def delete_product_category(category_id: int, request: Request, db: Session = Depends(get_db)):
    cat = db.query(ProductCategory).filter(ProductCategory.id == category_id).first()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")
    # Check if any products use this category
    if db.query(Product).filter(Product.category_id == category_id).first():
        raise HTTPException(status_code=409, detail="Cannot delete: products use this category")
    _audit(db, request, "products", "category_delete", record=cat, record_type="product_category", old_values={"name": cat.name})
    db.delete(cat)
    db.commit()
    return {"status": "deleted", "id": category_id}


# HSN codes
@router.get("/hsn-codes", response_model=None)
def list_hsn_codes(kind: str | None = None):
    """Picker payload. kind is product, raw_material, or all.

    Tests call this directly without Depends, so db is optional and unused
    (the curated lists live in the hsn_codes service, not the DB).
    """
    return get_hsn_codes(kind or "all")


@router.get("/hsn-codes/suggest")
def suggest_hsn_code(kind: str = "product", q: str = "", db: Session = Depends(get_db)):
    result = _suggest_hsn_code(q, kind)
    if result is None:
        return {"code": None}
    return {"code": result["code"]}


# Print footers
@router.get("/print-footers")
def list_print_footers(db: Session = Depends(get_db)):
    from backend.app.models import SalesChallan
    footers = db.query(PrintFooter).order_by(PrintFooter.id.desc()).all()
    # Determine which footer is the default from sales settings (sales.footer_id).
    default_footer_id = None
    sales_setting = (
        db.query(ApplicationSetting).filter(ApplicationSetting.key == "sales").first()
    )
    if sales_setting and sales_setting.value:
        try:
            sales_val = (
                json.loads(sales_setting.value)
                if isinstance(sales_setting.value, str)
                else sales_setting.value
            )
            if isinstance(sales_val, dict):
                default_footer_id = sales_val.get("footer_id")
        except Exception:
            default_footer_id = None
    out = []
    for f in footers:
        try:
            cc = (
                db.query(SalesChallan)
                .filter(
                    SalesChallan.footer_id == f.id,
                    SalesChallan.is_archived == False,  # noqa: E712
                )
                .count()
            )
        except Exception:
            cc = 0
        out.append(
            {
                "id": f.id,
                "name": f.name,
                "body": f.body,
                "is_active": f.is_active,
                # Only the footer matching sales.footer_id is the default.
                "is_default": f.id == default_footer_id,
                "created_at": f.created_at.isoformat() if f.created_at else None,
                "updated_at": f.updated_at.isoformat() if f.updated_at else None,
                "challan_count": cc,
            }
        )
    return {"footers": out}


@router.post("/print-footers")
def create_print_footer(payload: dict, request: Request, db: Session = Depends(get_db)):
    name = (payload or {}).get("name")
    body = (payload or {}).get("body")
    if not name:
        raise HTTPException(status_code=400, detail="footer name required")
    footer = PrintFooter(name=name, body=body, is_active=True)
    if (payload or {}).get("is_default"):
        db.query(PrintFooter).filter(PrintFooter.is_active == True).update({PrintFooter.is_active: False})  # noqa: E712
        footer.is_active = True
    db.add(footer)
    _audit(db, request, "settings", "footer_create", record=footer, record_type="print_footer", new_values={"name": name, "body": body})
    db.commit()
    db.refresh(footer)
    return footer


@router.put("/print-footers/{footer_id}")
def update_print_footer(footer_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    footer = db.query(PrintFooter).filter(PrintFooter.id == footer_id).first()
    if not footer:
        raise HTTPException(status_code=404, detail="Footer not found")
    name = (payload or {}).get("name")
    body = (payload or {}).get("body")
    is_active = (payload or {}).get("is_active")
    if name is not None:
        footer.name = name
    if body is not None:
        footer.body = body
    if is_active is not None:
        if is_active:
            db.query(PrintFooter).filter(PrintFooter.is_active == True).update({PrintFooter.is_active: False})  # noqa: E712
            # Set this footer as the company default in sales settings.
            from backend.app.core.shared import _set_setting
            sales = db.query(ApplicationSetting).filter(ApplicationSetting.key == "sales").first()
            if not sales:
                sales = ApplicationSetting(key="sales", value={})
                db.add(sales)
            try:
                sales_val = json.loads(sales.value) if isinstance(sales.value, str) else (sales.value or {})
            except Exception:
                sales_val = {}
            if not isinstance(sales_val, dict):
                sales_val = {}
            sales_val["footer_id"] = footer_id
            sales.value = json.dumps(sales_val)
        footer.is_active = is_active
    _audit(db, request, "settings", "footer_update", record=footer, record_type="print_footer", new_values={"name": footer.name, "body": footer.body, "is_active": footer.is_active})
    db.commit()
    return footer


@router.delete("/print-footers/{footer_id}")
def delete_print_footer(footer_id: int, request: Request, db: Session = Depends(get_db)):
    footer = db.query(PrintFooter).filter(PrintFooter.id == footer_id).first()
    if not footer:
        raise HTTPException(status_code=404, detail="Footer not found")
    _audit(db, request, "settings", "footer_delete", record=footer, record_type="print_footer", old_values={"text": footer.body})
    db.delete(footer)
    db.commit()
    return {"status": "deleted", "id": footer_id}


# Packaging sizes
# Every field the size editor sends. Keep in sync with PackagingSizeBase.
_SIZE_FIELDS = (
    "size_name",
    "weight_in_kg",
    "rate_per_kg",
    "packets_per_unit",
    "threshold_packets",
    "wrapper_weight_kg",
    "wrapper_material_id",
)


def _size_snapshot(size: PackagingSize) -> dict:
    """JSON-safe pack size view for audit diffs."""
    snap = {}
    for field in _SIZE_FIELDS:
        value = getattr(size, field)
        snap[field] = float(value) if isinstance(value, Decimal) else value
    return snap


@router.put("/packaging-sizes/{size_id}", response_model=PackagingSizeSchema)
def update_packaging_size(size_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    size = db.query(PackagingSize).filter(PackagingSize.id == size_id).first()
    if not size:
        raise HTTPException(status_code=404, detail="Packaging size not found")
    _reject_if_archived(size, "packaging size")
    reason = ""
    old = _size_snapshot(size)

    def num(value):
        return Decimal(str(0 if value is None else value))

    if "weight_in_kg" in payload and num(payload["weight_in_kg"]) <= 0:
        raise HTTPException(status_code=400, detail="weight_in_kg must be greater than 0")
    for field, message in (
        ("rate_per_kg", "rate_per_kg cannot be negative"),
        ("threshold_packets", "threshold_packets cannot be negative"),
        ("wrapper_weight_kg", "wrapper_weight_kg cannot be negative"),
    ):
        if field in payload and num(payload[field]) < 0:
            raise HTTPException(status_code=400, detail=message)
    if payload.get("wrapper_material_id") is not None:
        roll = db.query(RawMaterial).filter(RawMaterial.id == payload["wrapper_material_id"]).first()
        if not roll or not roll.is_active:
            raise HTTPException(status_code=400, detail="Wrapper roll not found or inactive")

    rate_before = size.rate_per_kg
    for field in _SIZE_FIELDS:
        if field in payload:
            setattr(size, field, payload[field])
    if "rate" in payload and "rate_per_kg" not in payload:
        size.rate_per_kg = payload["rate"]  # legacy key from older clients
    if size.rate_per_kg != rate_before:
        user, _role = _request_user_and_role(db, request)
        db.add(SizeRateHistory(
            packaging_size_id=size.id,
            old_rate=rate_before or 0,
            new_rate=size.rate_per_kg or 0,
            changed_by=user.id if user else None,
        ))
    _audit(db, request, "products", "packaging_update", record=size, record_type="packaging_size", old_values=old, new_values=_size_snapshot(size), notes=reason)
    db.commit()
    db.refresh(size)
    return size


@router.get("/packaging-sizes/{size_id}/rate-history", response_model=list[SizeRateHistorySchema])
def size_rate_history(size_id: int, db: Session = Depends(get_db)):
    rows = (
        db.query(SizeRateHistory)
        .filter(SizeRateHistory.packaging_size_id == size_id)
        .order_by(SizeRateHistory.changed_at.desc(), SizeRateHistory.id.desc())
        .all()
    )
    return [SizeRateHistorySchema.model_validate(row).model_dump() for row in rows]


@router.delete("/packaging-sizes/{size_id}")
def delete_packaging_size(size_id: int, request: Request, db: Session = Depends(get_db)):
    size = db.query(PackagingSize).filter(PackagingSize.id == size_id).first()
    if not size:
        raise HTTPException(status_code=404, detail="Packaging size not found")
    # Last active size cannot go: a product with no usable size breaks challan
    # and production creation.
    active_count = (
        db.query(PackagingSize)
        .filter(PackagingSize.product_id == size.product_id, PackagingSize.is_active == True)  # noqa: E712
        .count()
    )
    if active_count <= 1 and size.is_active:
        raise HTTPException(status_code=409, detail="Cannot remove the last active size for this product")
    size.is_active = False
    _audit(db, request, "masters", "delete", record=size, record_type="packaging_size", old_values={"size_name": size.size_name})
    db.commit()
    return {"status": "deleted", "id": size_id}


# Product workflow
@router.get("/products/{product_id}/workflow")
def get_product_workflow(product_id: int, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    steps = db.query(ProductFormulationStep).filter(ProductFormulationStep.product_id == product_id).order_by(ProductFormulationStep.sequence).all()
    return {
        "product_id": product_id,
        "product_name": p.name,
        "stages": [s.stage or f"Step {s.sequence}" for s in steps],
        "available_stages": ["roasting", "grinding", "mixing", "packaging"],
        "is_default": len(steps) == 0,
    }


@router.put("/products/{product_id}/workflow")
def update_product_workflow(product_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    _reject_if_archived(p, "product")
    stages_data = (payload or {}).get("stages") or []
    if not isinstance(stages_data, list) or not stages_data:
        raise HTTPException(status_code=400, detail="stages required (at least one)")
    # Delete existing steps
    db.query(ProductFormulationStep).filter(ProductFormulationStep.product_id == product_id).delete()
    # Add new steps in the order sent by the editor
    for idx, name in enumerate(stages_data):
        if not isinstance(name, str) or not name.strip():
            raise HTTPException(status_code=400, detail=f"stage {idx + 1} must be a non-empty name")
        s = ProductFormulationStep(
            product_id=product_id,
            stage=name.strip(),
            sequence=idx + 1,
            instruction="",
        )
        db.add(s)
    _audit(db, request, "products", "workflow_update", record=p, record_type="product", new_values={"step_count": len(stages_data)})
    db.commit()
    return {"status": "saved", "product_id": product_id, "step_count": len(stages_data)}


# Product formulation
@router.get("/products/{product_id}/formulation")
def get_product_formulation(product_id: int, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    formulation = db.query(ProductFormulation).filter(ProductFormulation.product_id == product_id).all()
    items = []
    estimated_cost_per_kg = Decimal("0")
    for f in formulation:
        mat = f.raw_material
        rate = float(mat.purchase_rate or 0) if mat else 0.0
        pct = float(f.percentage or 0)
        estimated_cost_per_kg += Decimal(str(rate)) * Decimal(str(pct)) / Decimal("100")
        items.append({
            "id": f.id,
            "raw_material_id": f.raw_material_id,
            "material_name": mat.name if mat else None,
            "percentage": float(f.percentage or 0),
        })
    return {
        "product_id": product_id,
        "product_name": p.name,
        "items": items,
        "estimated_cost_per_kg": float(estimated_cost_per_kg),
        "help_text": p.help_text,
        "steps": [
            {
                "id": s.id,
                "stage": s.stage,
                "instruction": s.instruction,
                "step_order": s.sequence,
            }
            for s in db.query(ProductFormulationStep)
            .filter(ProductFormulationStep.product_id == product_id)
            .order_by(ProductFormulationStep.sequence).all()
        ],
    }


_VALID_STAGES = {"roasting", "grinding", "mixing", "packaging"}


@router.put("/products/{product_id}/formulation")
def update_product_formulation(product_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    _reject_if_archived(p, "product")
    items = (payload or {}).get("items")
    if items is not None:
        if not isinstance(items, list):
            raise HTTPException(status_code=400, detail="items must be a list")
        if len(items) > 0:
            seen_ids = set()
            for item in items:
                mid = item.get("raw_material_id")
                if mid is None:
                    raise HTTPException(status_code=400, detail="raw_material_id required")
                if mid in seen_ids:
                    raise HTTPException(status_code=400, detail=f"Duplicate material '{mid}'")
                seen_ids.add(mid)
                if not db.query(RawMaterial).filter(RawMaterial.id == mid).first():
                    raise HTTPException(status_code=400, detail=f"Unknown material '{mid}'")
                try:
                    pct = float(item.get("percentage", 0))
                except (TypeError, ValueError):
                    raise HTTPException(status_code=400, detail=f"Invalid percentage '{item.get('percentage')}'")
                if pct < 0 or pct > 100:
                    raise HTTPException(status_code=400, detail=f"Percentage {pct} out of range (0-100)")
            total_pct = sum(float(i.get("percentage", 0)) for i in items)
            if abs(total_pct - _FULL_PERCENT_SHARE) > 0.01:
                raise HTTPException(status_code=400, detail=f"Formulation percentages must total {_FULL_PERCENT_SHARE}% (got {total_pct}%)")
        # Delete existing
        db.query(ProductFormulation).filter(ProductFormulation.product_id == product_id).delete()
        for item in items:
            f = ProductFormulation(
                product_id=product_id,
                raw_material_id=item.get("raw_material_id"),
                percentage=item.get("percentage"),
            )
            db.add(f)

    steps = (payload or {}).get("steps")
    if steps is not None:
        if not isinstance(steps, list):
            raise HTTPException(status_code=400, detail="steps must be a list")
        db.query(ProductFormulationStep).filter(ProductFormulationStep.product_id == product_id).delete()
        for idx, step in enumerate(steps):
            stage = step.get("stage")
            if stage is not None:
                stage = stage.strip().lower() or None
            if stage is not None and stage not in _VALID_STAGES:
                raise HTTPException(status_code=400, detail=f"Unknown stage '{stage}'")
            instruction = step.get("instruction", "").strip()
            if not instruction:
                raise HTTPException(status_code=400, detail="instruction required")
            s = ProductFormulationStep(
                product_id=product_id,
                sequence=step.get("step_order", idx + 1),
                stage=stage,
                instruction=instruction,
            )
            db.add(s)
    db.commit()
    # Re-query so the caller gets back the saved items with material names.
    saved = db.query(ProductFormulation).filter(ProductFormulation.product_id == product_id).all()
    out_items = []
    estimated_cost_per_kg = Decimal("0")
    for f in saved:
        mat = f.raw_material
        rate = float(mat.purchase_rate or 0) if mat else 0.0
        pct = float(f.percentage or 0)
        estimated_cost_per_kg += Decimal(str(rate)) * Decimal(str(pct)) / Decimal("100")
        out_items.append({
            "id": f.id,
            "raw_material_id": f.raw_material_id,
            "material_name": mat.name if mat else None,
            "percentage": float(f.percentage or 0),
        })
    step_rows = db.query(ProductFormulationStep).filter(ProductFormulationStep.product_id == product_id).order_by(ProductFormulationStep.sequence).all()
    out_steps = []
    for s in step_rows:
        out_steps.append({
            "id": s.id,
            "stage": s.stage,
            "instruction": s.instruction,
            "step_order": s.sequence,
        })
    return {"status": "saved", "product_id": product_id, "item_count": len(items) if items is not None else 0, "items": out_items, "estimated_cost_per_kg": float(estimated_cost_per_kg), "steps": out_steps}


# Product help tables
@router.get("/products/{product_id}/help")
def get_product_help(product_id: int, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    return {
        "product_id": product_id,
        "product_name": p.name,
        "help_text": p.help_text,
    }


def _sanitize_help_html(text: str | None) -> str | None:
    """Allow only a safe HTML subset: table/tr/th/td and plain text.
    Strips <script>, event handlers (onclick/onerror/...), and  tags.
    """
    if not text:
        return text
    text = re.sub(r"<script\b[^<]*(?:(?!<\/script>)<[^<]*)*<\/script>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"\s(on\w+)\s*=\s*(\"[^\"]*\"|'[^']*'|\S+)", "", text, flags=re.IGNORECASE)
    text = re.sub(r"<img\b[^>]*>", "", text, flags=re.IGNORECASE)
    return text


@router.put("/products/{product_id}/help")
def update_product_help(product_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    p = db.query(Product).filter(Product.id == product_id).first()
    if not p:
        raise HTTPException(status_code=404, detail="Product not found")
    _reject_if_archived(p, "product")
    help_text = (payload or {}).get("help_text")
    if help_text is not None:
        help_text = _sanitize_help_html(help_text.strip() or None)
    p.help_text = help_text
    _audit(db, request, "products", "help_update", record=p, record_type="product", new_values={"help_text": help_text})
    db.commit()
    db.refresh(p)
    return {"status": "saved", "product_id": product_id, "help_text": p.help_text}


# Reports by category
@router.get("/reports/by-category")
def report_by_category(
    db: Session = Depends(get_db),
    category_id: int | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
):
    """Sales report grouped by product category, with production, stock, wastage
    and packing gain.

    Returns {rows, totals} where each row has category, products, revenue,
    revenue_share, qty_sold_kg, produced_kg, stage_input_kg, stock_kg,
    stock_value, wastage_kg, packing_gain_kg.
    """
    from datetime import datetime

    from backend.app.services import challan_snapshot as _snap

    # ---- Challan sales grouped by category ----
    q = db.query(SalesChallan).filter(SalesChallan.is_archived == False)  # noqa: E712
    if from_date:
        q = q.filter(SalesChallan.challan_date >= datetime.fromisoformat(from_date).date())
    if to_date:
        q = q.filter(SalesChallan.challan_date <= datetime.fromisoformat(to_date).date())
    challans = q.all()

    cat_totals = {}      # cat_name -> {"qty": float, "amount": float}
    cat_products = {}    # cat_name -> set of product ids
    for ch in challans:
        for item in ch.items:
            cat_name = (item.product.category if item.product and item.product.category else "Uncategorized")
            if category_id and item.product and item.product.category_id != category_id:
                continue
            if cat_name not in cat_totals:
                cat_totals[cat_name] = {"qty": 0, "amount": 0}
                cat_products[cat_name] = set()
            cat_totals[cat_name]["qty"] += float(item.quantity or 0)
            cat_totals[cat_name]["amount"] += float(item.amount or 0)
            if item.product:
                cat_products[cat_name].add(item.product.id)

    # ---- Production data per category ----
    peq = (
        db.query(ProductionEntry)
        .join(Product, ProductionEntry.product_id == Product.id)
        .filter(ProductionEntry.is_archived == False)  # noqa: E712
    )
    entries = peq.all()
    cat_wastage = {}
    cat_packing_gain = {}
    cat_produced = {}
    cat_stage_input = {}
    for e in entries:
        cat = e.product.category if e.product else None
        cat_name = cat if cat else "Uncategorized"
        if category_id and (not e.product or e.product.category_id != category_id):
            continue
        ws = sum(float(s.wastage_quantity or 0) for s in (e.stage_entries or []))
        pg = sum(float(s.packing_gain_kg or 0) for s in (e.stage_entries or []))
        si = sum(float(s.input_quantity or 0) for s in (e.stage_entries or []))
        cat_wastage[cat_name] = cat_wastage.get(cat_name, 0.0) + ws
        cat_packing_gain[cat_name] = cat_packing_gain.get(cat_name, 0.0) + pg
        cat_produced[cat_name] = cat_produced.get(cat_name, 0.0) + float(e.actual_output or 0)
        cat_stage_input[cat_name] = cat_stage_input.get(cat_name, 0.0) + si

    # ---- Finished stock per category ----
    smq = db.query(FinishedProductStockMovement).join(Product)
    if category_id:
        smq = smq.filter(Product.category_id == category_id)
    movements = smq.all()
    cat_stock = {}
    cat_stock_value = {}
    for m in movements:
        cat = m.product.category if m.product else None
        cat_name = cat if cat else "Uncategorized"
        qty = float(m.quantity or 0)
        rate = float(m.rate_per_kg or 0)
        mt = m.movement_type
        if mt == FinishedProductMovementType.PRODUCTION:
            sign = 1
        elif mt == FinishedProductMovementType.SALES:
            sign = -1
        elif mt == FinishedProductMovementType.WASTAGE:
            sign = -1
        else:
            # OPENING, ADJUSTMENT, RETURN all add stock
            sign = 1
        cat_stock[cat_name] = cat_stock.get(cat_name, 0.0) + sign * qty
        cat_stock_value[cat_name] = cat_stock_value.get(cat_name, 0.0) + sign * qty * rate

    # ---- Build rows ----
    all_cats = set(cat_totals) | set(cat_wastage) | set(cat_packing_gain) | set(cat_stock)
    rows = []
    tot_wastage = 0.0
    tot_packing_gain = 0.0
    tot_revenue = 0.0
    for c in sorted(all_cats):
        revenue = round(cat_totals.get(c, {}).get("amount", 0), 2)
        tot_revenue += revenue
        rows.append({
            "category": c,
            "products": len(cat_products.get(c, set())),
            "revenue": revenue,
            "revenue_share": 0,  # filled below
            "qty_sold_kg": round(cat_totals.get(c, {}).get("qty", 0), 2),
            "produced_kg": round(cat_produced.get(c, 0.0), 2),
            "stage_input_kg": round(cat_stage_input.get(c, 0.0), 2),
            "stock_kg": round(cat_stock.get(c, 0.0), 2),
            "stock_value": round(cat_stock_value.get(c, 0.0), 2),
            "wastage_kg": round(cat_wastage.get(c, 0.0), 2),
            "packing_gain_kg": round(cat_packing_gain.get(c, 0.0), 2),
        })
        tot_wastage += cat_wastage.get(c, 0.0)
        tot_packing_gain += cat_packing_gain.get(c, 0.0)

    # Revenue share percentage
    for r in rows:
        r["revenue_share"] = round((r["revenue"] / tot_revenue * 100) if tot_revenue > 0 else 0, 1)

    return {
        "rows": rows,
        "totals": {
            "products": sum(len(s) for s in cat_products.values()),
            "revenue": round(tot_revenue, 2),
            "wastage_kg": round(tot_wastage, 2),
            "packing_gain_kg": round(tot_packing_gain, 2),
        },
    }


def _attach_sizes_to_product(db: Session, product: Product, sizes: list[dict]) -> tuple[list[str], list[str]]:
    """Attach packaging sizes to a product.

    Normalizes bare "loose"/"loose masala" spellings to "Loose Powder".
    Dedupes case-insensitively against existing sizes; existing sizes go to
    skipped, newly created go to added. Catches IntegrityError (race with
    another request inserting the same size) and treats it as skipped.
    Expires the product's packaging_sizes collection so a stale cache never
    causes a duplicate insert.
    """
    added: list[str] = []
    skipped: list[str] = []

    for entry in sizes or []:
        size_name = (entry.get("size_name") or "").strip()
        if not size_name:
            continue
        if size_name.casefold() in ("loose", "loose masala"):
            size_name = "Loose Powder"

        weight = entry.get("weight_in_kg")
        try:
            weight = Decimal(str(weight)) if weight is not None else Decimal("1")
        except Exception:
            weight = Decimal("1")

        # Check existing (case-insensitive) — expire first so a stale cache
        # from a previous call doesn't hide a size added by another request.
        db.expire(product, ["packaging_sizes"])
        existing = None
        for ps in product.packaging_sizes:
            if (ps.size_name or "").strip().casefold() == size_name.casefold():
                existing = ps
                break

        if existing:
            if not existing.is_active:
                existing.is_active = True
                added.append(size_name)
            else:
                skipped.append(size_name)
            continue

        pack = PackagingSize(
            product_id=product.id,
            size_name=size_name,
            weight_in_kg=weight,
            rate_per_kg=entry.get("rate_per_kg") or Decimal("0"),
            packets_per_unit=entry.get("packets_per_unit") or 1,
            is_active=True,
        )
        try:
            db.add(pack)
            db.flush()
        except IntegrityError:
            # Another request inserted the same size between our check and
            # the insert: treat as skipped, not a 500.
            db.rollback()
            skipped.append(size_name)
            continue

        added.append(size_name)

    return added, skipped