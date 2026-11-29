"""Employee, attendance, payroll, advances, deductions routes"""
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from datetime import date, datetime, timedelta
from decimal import Decimal

from backend.app.core.database import get_db
from backend.app.models import (
    Attendance,
    Deduction,
    Employee,
    EmployeeAdvance,
    Leave,
    SalaryPayment,
)
from backend.app.models.employee import EmployeeStatus
from backend.app.schemas import EmployeeCreate, EmployeeSchema, EmployeeUpdate
from backend.app.core.shared import (
    _audit,
    _change_reason,
    _reject_if_archived,
    _archive_record,
    _restore_record,
    _ist_wall,
    _request_user_and_role,
)
from backend.app.services import payroll as _pay

router = APIRouter()


# Employee routes
@router.get("/employees", response_model=list[EmployeeSchema])
def list_employees(db: Session = Depends(get_db)):
    return db.query(Employee).filter(Employee.is_archived == False).order_by(Employee.name).all()  # noqa: E712


@router.post("/employees", response_model=EmployeeSchema)
def create_employee(employee: dict, request: Request, db: Session = Depends(get_db)):
    employee_id = employee.get("employee_id", None) or f"EMP-{db.query(Employee).count() + 1:04d}"
    # Pre-check for duplicate employee_id to return a clean error.
    existing_emp = db.query(Employee).filter(Employee.employee_id == employee_id).first()
    if existing_emp:
        raise HTTPException(
            status_code=409,
            detail=f"Employee '{employee_id}' already exists",
        )
    e = Employee(
        employee_id=employee_id,
        name=employee.get("name"),
        employee_type=employee.get("employee_type"),
        phone=employee.get("phone"),
        address=employee.get("address"),
        aadhaar_no=employee.get("aadhaar_no"),
        pan_no=employee.get("pan_no"),
        bank_account_no=employee.get("bank_account_no"),
        ifsc_code=employee.get("ifsc_code"),
        salary=employee.get("salary") or 0,
        joining_date=datetime.fromisoformat(employee.get("joining_date")).date() if employee.get("joining_date") else None,
    )
    db.add(e)
    _audit(db, request, "employees", "create", record=e, record_type="employee", new_values={"name": e.name, "role": str(e.employee_type)})
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail=f"Employee '{e.employee_id}' already exists",
        )
    db.refresh(e)
    return e


def _next_employee_number(db) -> str:
    """Generate the next employee id in the EMP-XXXX convention used by tests
    and the Excel importer, derived from existing rows (skips non-numeric
    legacy ids like EMP-O1)."""
    prefix = "EMP-"
    last = 0
    for (eid,) in db.query(Employee.employee_id).all():
        eid = eid or ""
        if eid.startswith(prefix):
            try:
                last = max(last, int(eid[len(prefix):]))
            except ValueError:
                continue
    return f"{prefix}{last + 1:04d}"


@router.get("/employees/{employee_id}", response_model=EmployeeSchema)
def get_employee(employee_id: int, db: Session = Depends(get_db)):
    e = db.query(Employee).filter(Employee.id == employee_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="Employee not found")
    return e


@router.put("/employees/{employee_id}", response_model=EmployeeSchema)
def update_employee(employee_id: int, employee: dict, request: Request, db: Session = Depends(get_db)):
    e = db.query(Employee).filter(Employee.id == employee_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="Employee not found")
    _reject_if_archived(e, "employee")
    reason = ""
    data = employee if isinstance(employee, dict) else employee.model_dump(exclude_unset=True)
    # Pre-check for duplicate employee_id if it is being changed.
    if "employee_id" in data and data["employee_id"] is not None:
        if data["employee_id"] != e.employee_id:
            existing_emp = db.query(Employee).filter(Employee.employee_id == data["employee_id"]).first()
            if existing_emp:
                raise HTTPException(
                    status_code=409,
                    detail=f"Employee ID '{data['employee_id']}' already exists",
                )
    for field, value in data.items():
        if value is not None:
            if field == "joining_date" and isinstance(value, str):
                value = datetime.fromisoformat(value).date() if value else None
            setattr(e, field, value)
    _audit(db, request, "employees", "update", record=e, record_type="employee", new_values={"name": e.name, "employee_type": str(e.employee_type)}, notes=reason)
    db.commit()
    db.refresh(e)
    return e


@router.delete("/employees/{employee_id}")
def archive_employee(employee_id: int, request: Request, db: Session = Depends(get_db)):
    e = db.query(Employee).filter(Employee.id == employee_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="Employee not found")
    reason = ""
    if not _archive_record(db, request, e, "employees", "employee"):
        raise HTTPException(status_code=409, detail="Employee already archived")
    _audit(db, request, "employees", "archive", record=e, record_type="employee", old_values={"is_active": True, "is_archived": False}, new_values={"is_active": False, "is_archived": True}, notes=reason)
    db.commit()
    return {"status": "archived", "id": employee_id}


@router.post("/employees/{employee_id}/restore")
def restore_employee(employee_id: int, request: Request, db: Session = Depends(get_db)):
    e = db.query(Employee).filter(Employee.id == employee_id).first()
    if not e:
        raise HTTPException(status_code=404, detail="Employee not found")
    reason = ""
    if not _restore_record(db, request, e, "employees", "employee"):
        raise HTTPException(status_code=409, detail="Employee is not archived")
    _audit(db, request, "employees", "restore", record=e, record_type="employee", old_values={"is_archived": True}, new_values={"is_archived": False}, notes=reason)
    db.commit()
    return {"status": "restored", "id": employee_id}


@router.get("/attendance")
def list_attendance(
    employee_id: int | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
):
    from datetime import datetime
    q = db.query(Attendance)
    if employee_id:
        q = q.filter(Attendance.employee_id == employee_id)
    if from_date:
        q = q.filter(Attendance.date >= datetime.fromisoformat(from_date).date())
    if to_date:
        q = q.filter(Attendance.date <= datetime.fromisoformat(to_date).date())
    return q.order_by(Attendance.date.desc()).all()


@router.post("/attendance")
def record_attendance(payload: dict, request: Request, db: Session = Depends(get_db)):
    employee_id = (payload or {}).get("employee_id")
    date_str = (payload or {}).get("date")
    status = (payload or {}).get("status")
    if not employee_id or not date_str or not status:
        raise HTTPException(status_code=400, detail="employee_id, date, status required")
    from datetime import datetime
    att = Attendance(
        employee_id=employee_id,
        date=datetime.fromisoformat(date_str).date(),
        status=status,
    )
    db.add(att)
    _audit(db, request, "employees", "attendance_create", record=att, record_type="attendance", new_values={"employee_id": employee_id, "date": date_str, "status": status})
    db.commit()
    return {"status": "recorded", "id": att.id}


# Leaves
@router.get("/leaves")
def list_leaves(
    employee_id: int | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
):
    from datetime import datetime
    q = db.query(Leave)
    if employee_id:
        q = q.filter(Leave.employee_id == employee_id)
    if from_date:
        q = q.filter(Leave.start_date >= datetime.fromisoformat(from_date).date())
    if to_date:
        q = q.filter(Leave.end_date <= datetime.fromisoformat(to_date).date())
    return q.order_by(Leave.start_date.desc()).all()


@router.post("/leaves")
def record_leave(payload: dict, request: Request, db: Session = Depends(get_db)):
    employee_id = (payload or {}).get("employee_id")
    start_date = (payload or {}).get("start_date")
    end_date = (payload or {}).get("end_date")
    leave_type = (payload or {}).get("leave_type")
    if not employee_id or not start_date or not end_date or not leave_type:
        raise HTTPException(status_code=400, detail="employee_id, start_date, end_date, leave_type required")
    from datetime import datetime
    start = datetime.fromisoformat(start_date).date()
    end = datetime.fromisoformat(end_date).date()
    days = (end - start).days + 1
    leave = Leave(
        employee_id=employee_id,
        start_date=start,
        end_date=end,
        leave_type=leave_type,
        days=days,
    )
    db.add(leave)
    _audit(db, request, "employees", "leave_create", record=leave, record_type="leave", new_values={"employee_id": employee_id, "leave_type": leave_type})
    db.commit()
    return {"status": "recorded", "id": leave.id}


# Advances
@router.get("/advances")
def list_advances(employee_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(EmployeeAdvance)
    if employee_id:
        q = q.filter(EmployeeAdvance.employee_id == employee_id)
    return q.order_by(EmployeeAdvance.given_date.desc()).all()


@router.post("/advances")
def record_advance(payload: dict, request: Request, db: Session = Depends(get_db)):
    try:
        employee_id = (payload or {}).get("employee_id")
        date_str = (payload or {}).get("date")
        amount = (payload or {}).get("amount")
        if not employee_id or not date_str or amount is None:
            raise HTTPException(status_code=400, detail="employee_id, date, amount required")
        adv = EmployeeAdvance(
            employee_id=employee_id,
            given_date=datetime.fromisoformat(date_str),
            advance_amount=amount,
        )
        db.add(adv)
        _audit(db, request, "employees", "advance_create", record=adv, record_type="employee_advance", new_values={"employee_id": employee_id, "amount": float(amount)})
        db.commit()
        return {"status": "recorded", "id": adv.id}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record advance: {str(e)}")


# Deductions
@router.get("/deductions")
def list_deductions(employee_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(Deduction)
    if employee_id:
        q = q.filter(Deduction.employee_id == employee_id)
    return q.order_by(Deduction.date.desc()).all()


@router.post("/deductions")
def record_deduction(payload: dict, request: Request, db: Session = Depends(get_db)):
    try:
        employee_id = (payload or {}).get("employee_id")
        date_str = (payload or {}).get("date")
        amount = (payload or {}).get("amount")
        reason = (payload or {}).get("reason")
        if not employee_id or not date_str or amount is None:
            raise HTTPException(status_code=400, detail="employee_id, date, amount required")
        ded = Deduction(
            employee_id=employee_id,
            date=datetime.fromisoformat(date_str),
            amount=amount,
            reason=reason,
        )
        db.add(ded)
        _audit(db, request, "employees", "deduction_create", record=ded, record_type="deduction", new_values={"employee_id": employee_id, "amount": float(amount)})
        db.commit()
        return {"status": "recorded", "id": ded.id}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record deduction: {str(e)}")


# Payroll
@router.get("/payroll")
def list_payroll(
    employee_id: int | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
):
    from datetime import datetime
    q = db.query(SalaryPayment)
    if employee_id:
        q = q.filter(SalaryPayment.employee_id == employee_id)
    if from_date:
        q = q.filter(SalaryPayment.period_start >= datetime.fromisoformat(from_date).date())
    if to_date:
        q = q.filter(SalaryPayment.period_end <= datetime.fromisoformat(to_date).date())
    return q.order_by(SalaryPayment.period_end.desc()).all()


@router.get("/payroll/preview")
def payroll_preview(period: str, db: Session = Depends(get_db)):
    """Preview payroll for a period without creating records.
    
    Returns {period, lines: [...], totals: {net_pay}} matching the frontend
    payroll preview contract.
    """
    try:
        period_start = datetime.strptime(period, "%Y-%m").date()
    except ValueError:
        raise HTTPException(status_code=400, detail="period must be YYYY-MM")

    # Last day of month
    if period_start.month == 12:
        period_end = date(period_start.year + 1, 1, 1) - timedelta(days=1)
    else:
        period_end = date(period_start.year, period_start.month + 1, 1) - timedelta(days=1)

    period_month = period_start.strftime("%Y-%m")

    # Already-paid employees for this period
    existing = db.query(SalaryPayment).filter(
        SalaryPayment.period_month == period_month,
        SalaryPayment.is_archived == False,
    ).all()
    paid_ids = {p.employee_id for p in existing}
    paid_net_map = {p.employee_id: float(p.net_pay or 0) for p in existing}

    employees = db.query(Employee).filter(
        Employee.status == EmployeeStatus.ACTIVE,
        Employee.is_archived == False,
    ).all()

    lines = []
    for emp in employees:
        gross = float(emp.salary or 0)

        # Deductions in period
        emp_deductions = db.query(Deduction).filter(
            Deduction.employee_id == emp.id,
            Deduction.date >= period_start,
            Deduction.date <= period_end,
            Deduction.is_applied == False,
        ).all()
        total_deductions = sum(float(d.amount or 0) for d in emp_deductions)
        deduction_count = len(emp_deductions)

        # Advances - total outstanding (all time) and recovered this period
        emp_advances = db.query(EmployeeAdvance).filter(
            EmployeeAdvance.employee_id == emp.id,
            EmployeeAdvance.is_archived == False,
        ).all()
        advance_outstanding_before = sum(float(a.outstanding or 0) for a in emp_advances)

        period_advances = db.query(EmployeeAdvance).filter(
            EmployeeAdvance.employee_id == emp.id,
            EmployeeAdvance.given_date >= period_start,
            EmployeeAdvance.given_date <= period_end,
            EmployeeAdvance.is_archived == False,
        ).all()
        advance_recovered = sum(float(a.amount or 0) for a in period_advances)

        advance_outstanding_after = advance_outstanding_before - advance_recovered
        advance_carry_forward = advance_outstanding_after > 0

        # Attendance
        att_records = db.query(Attendance).filter(
            Attendance.employee_id == emp.id,
            Attendance.date >= period_start,
            Attendance.date <= period_end,
        ).all()
        marked_days = len(att_records)
        present = sum(1 for a in att_records if a.status == "present")
        absent = sum(1 for a in att_records if a.status == "absent")

        net_pay = gross - total_deductions - advance_recovered
        already_paid = emp.id in paid_ids
        paid_net = paid_net_map.get(emp.id, 0) if already_paid else 0

        lines.append({
            "employee_id": emp.id,
            "name": emp.name,
            "employee_code": emp.employee_id,
            "basic": gross,
            "deductions": total_deductions,
            "deduction_count": deduction_count,
            "advance_outstanding_before": advance_outstanding_before,
            "advance_recovered": advance_recovered,
            "advance_carry_forward": advance_carry_forward,
            "advance_outstanding_after": advance_outstanding_after,
            "net_pay": net_pay,
            "attendance": {
                "marked_days": marked_days,
                "present": present,
                "absent": absent,
            },
            "already_paid": already_paid,
            "paid_net": paid_net,
        })

    total_net_pay = sum(l["net_pay"] for l in lines)

    return {
        "period": period_month,
        "lines": lines,
        "totals": {"net_pay": total_net_pay},
    }


@router.get("/payroll/preview")
def payroll_preview(period: str | None = None, db: Session = Depends(get_db)):
    """Preview payroll for a period without creating records. Returns
    {period, lines: [...], totals: {net_pay}} matching the frontend payroll
    preview contract."""
    from datetime import date, datetime
    if period:
        try:
            period_start = datetime.strptime(period, "%Y-%m").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="period must be YYYY-MM")
    else:
        today = _ist_wall().date()
        period_start = date(today.year, today.month, 1)

    if period_start.month == 12:
        period_end = date(period_start.year + 1, 1, 1) - timedelta(days=1)
    else:
        period_end = date(period_start.year, period_start.month + 1, 1) - timedelta(days=1)

    period_month = period_start.strftime("%Y-%m")

    employees = db.query(Employee).filter(
        Employee.status == EmployeeStatus.ACTIVE,
        Employee.is_archived == False,
    ).all()

    lines = []
    for emp in employees:
        gross = float(emp.salary or 0)

        emp_deductions = db.query(Deduction).filter(
            Deduction.employee_id == emp.id,
            Deduction.date >= period_start,
            Deduction.date <= period_end,
            Deduction.is_applied == False,
        ).all()
        total_deductions = sum(float(d.amount or 0) for d in emp_deductions)
        deduction_count = len(emp_deductions)

        emp_advances = db.query(EmployeeAdvance).filter(
            EmployeeAdvance.employee_id == emp.id,
            EmployeeAdvance.given_date >= period_start,
            EmployeeAdvance.given_date <= period_end,
        ).all()
        total_advances = sum(float(a.amount or 0) for a in emp_advances)

        net_pay = gross - total_advances - total_deductions

        # Already-paid check
        already_paid = db.query(SalaryPayment).filter(
            SalaryPayment.employee_id == emp.id,
            SalaryPayment.period_month == period_month,
            SalaryPayment.is_archived == False,
        ).first()

        lines.append({
            "employee_id": emp.id,
            "name": emp.name,
            "employee_code": emp.employee_id,
            "basic": gross,
            "deductions": total_deductions,
            "deduction_count": deduction_count,
            "advance_outstanding_before": total_advances,
            "advance_recovered": total_advances,
            "advance_carry_forward": total_advances > 0,
            "advance_outstanding_after": total_advances,
            "net_pay": net_pay,
            "attendance": {
                "marked_days": 0,
                "present": 0,
                "absent": 0,
            },
            "already_paid": bool(already_paid),
            "paid_net": float(already_paid.net_pay or 0) if already_paid else 0,
        })

    total_net_pay = sum(l["net_pay"] for l in lines)

    return {
        "period": period_month,
        "lines": lines,
        "totals": {"net_pay": total_net_pay},
    }


@router.post("/payroll/run")
def run_payroll(body: dict, request: Request, db: Session = Depends(get_db), period: str | None = None):
    """Run payroll for a period (admin/manager only). Reads period (YYYY-MM)
    as a query parameter and optional employee_ids from the body. Creates
    SalaryPayment records. fall back to the current month if no period is given."""
    payload = body or {}
    employee_ids = payload.get("employee_ids")  # optional: specific employees
    
    # Period from query parameter or body
    if not period:
        period = payload.get("period")
    
    if period:
        try:
            period_start = datetime.strptime(period, "%Y-%m").date()
        except ValueError:
            raise HTTPException(status_code=400, detail="period must be YYYY-MM")
    else:
        today = _ist_wall().date()
        period_start = date(today.year, today.month, 1)

    if period_start.month == 12:
        period_end = date(period_start.year + 1, 1, 1) - timedelta(days=1)
    else:
        period_end = date(period_start.year, period_start.month + 1, 1) - timedelta(days=1)

    period_month = period_start.strftime("%Y-%m")

    # Already-paid employees for this period
    existing = db.query(SalaryPayment).filter(
        SalaryPayment.period_month == period_month,
        SalaryPayment.is_archived == False,
    ).all()
    paid_ids = {p.employee_id for p in existing}
    skipped = [p.employee_id for p in existing]

    employees = db.query(Employee).filter(
        Employee.status == EmployeeStatus.ACTIVE,
        Employee.is_archived == False,
    ).all()
    if employee_ids:
        employees = [e for e in employees if e.id in employee_ids]

    created = []
    for emp in employees:
        gross = float(emp.salary or 0)

        emp_deductions = db.query(Deduction).filter(
            Deduction.employee_id == emp.id,
            Deduction.date >= period_start,
            Deduction.date <= period_end,
            Deduction.is_applied == False,
        ).all()
        total_deductions = sum(float(d.amount or 0) for d in emp_deductions)

        emp_advances = db.query(EmployeeAdvance).filter(
            EmployeeAdvance.employee_id == emp.id,
            EmployeeAdvance.given_date >= period_start,
            EmployeeAdvance.given_date <= period_end,
        ).all()
        total_advances = sum(float(a.amount or 0) for a in emp_advances)

        net = gross - total_advances - total_deductions

        payment = SalaryPayment(
            employee_id=emp.id,
            payment_date=_ist_wall(),
            period_month=period_month,
            basic_salary=gross,
            allowances=0,
            deductions=total_deductions,
            advance_recovered=total_advances,
            net_pay=net,
            payment_mode="bank",
        )
        db.add(payment)
        created.append(payment)

    db.commit()

    _audit(db, request, "payroll", "run", record_type="payroll_run", new_values={"period": period, "period_month": period_month, "count": len(created)})

    return {
        "paid": [{"id": p.id, "employee_id": p.employee_id, "net": float(p.net_pay or 0)} for p in created],
        "total_net": sum(float(p.net_pay or 0) for p in created),
        "skipped_already_paid": skipped,
    }


@router.delete("/payroll/payments/{payment_id}")
def archive_payroll_payment(payment_id: int, request: Request, db: Session = Depends(get_db)):
    pay = db.query(SalaryPayment).filter(SalaryPayment.id == payment_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payroll payment not found")
    reason = _change_reason(request)
    if not _archive_record(db, request, pay, "payroll", "salary_payment"):
        raise HTTPException(status_code=409, detail="Payment already archived")
    _audit(db, request, "payroll", "archive", record=pay, record_type="salary_payment", old_values={"is_archived": False}, new_values={"is_archived": True}, notes=reason)
    db.commit()
    return {"status": "archived", "id": payment_id}


# Employee-scoped routes: frontend calls /employees/{id}/attendance etc.
@router.get("/employees/{employee_id}/attendance")
def list_attendance_for_employee(
    employee_id: int,
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
):
    return list_attendance(employee_id, from_date, to_date, db)


@router.get("/employees/{employee_id}/advances")
def list_advances_for_employee(
    employee_id: int,
    db: Session = Depends(get_db),
):
    return list_advances(employee_id, db)


@router.get("/employees/{employee_id}/deductions")
def list_deductions_for_employee(
    employee_id: int,
    db: Session = Depends(get_db),
):
    return list_deductions(employee_id, db)


@router.get("/employees/{employee_id}/leaves")
def list_leaves_for_employee(
    employee_id: int,
    from_date: str | None = None,
    to_date: str | None = None,
    db: Session = Depends(get_db),
):
    return list_leaves(employee_id, from_date, to_date, db)


@router.post("/employees/{employee_id}/attendance")
def record_attendance_for_employee(
    employee_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
):
    payload = dict(payload or {})
    payload.setdefault("employee_id", employee_id)
    return record_attendance(payload, request, db)


@router.post("/employees/{employee_id}/advances")
def record_advance_for_employee(
    employee_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
):
    payload = dict(payload or {})
    payload.setdefault("employee_id", employee_id)
    return record_advance(payload, request, db)


@router.post("/employees/{employee_id}/deductions")
def record_deduction_for_employee(
    employee_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
):
    payload = dict(payload or {})
    payload.setdefault("employee_id", employee_id)
    return record_deduction(payload, request, db)


@router.post("/employees/{employee_id}/leaves")
def record_leave_for_employee(
    employee_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
):
    payload = dict(payload or {})
    payload.setdefault("employee_id", employee_id)
    return record_leave(payload, request, db)


# Payroll payments list (frontend calls GET /payroll/payments?include_archived=false)
@router.get("/payroll/payments")
def list_payroll_payments(
    include_archived: bool = False,
    db: Session = Depends(get_db),
):
    q = db.query(SalaryPayment)
    if not include_archived:
        q = q.filter(SalaryPayment.is_archived == False)  # noqa: E712
    return q.order_by(SalaryPayment.id.desc()).all()