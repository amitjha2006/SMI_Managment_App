"""Employee, attendance, payroll, advances, deductions routes"""
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, or_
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
    EmployeeAllowance,
    EmployeeHoliday,
    Leave,
    Overtime,
    Holiday,
    PayrollPeriod,
    StatutoryDeduction,
    SalaryPayment,
)
from backend.app.models.employee import EmployeeStatus, EmployeeType
from backend.app.schemas import (
    EmployeeAllowanceCreate,
    EmployeeAllowanceSchema,
    EmployeeCreate,
    EmployeeSchema,
    EmployeeUpdate,
    EmployeeHolidayCreate,
    EmployeeHolidaySchema,
    OvertimeCreate,
    OvertimeSchema,
    HolidayCreate,
    HolidaySchema,
)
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
from backend.app.services import pdf_export as _pdf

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
        employee_type=EmployeeType(employee.get("employee_type")) if employee.get("employee_type") else None,
        status=EmployeeStatus(employee.get("status")) if employee.get("status") else EmployeeStatus.ACTIVE,
        phone=employee.get("phone"),
        address=employee.get("address"),
        aadhaar_no=employee.get("aadhaar_no"),
        pan_no=employee.get("pan_no"),
        bank_account_no=employee.get("bank_account_no"),
        ifsc_code=employee.get("ifsc_code"),
        salary=employee.get("salary") or 0,
        designation=employee.get("designation"),
        department=employee.get("department"),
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
        if value is not None and value != "":
            if field == "joining_date" and isinstance(value, str):
                value = datetime.fromisoformat(value).date() if value else None
            elif field == "employee_type" and isinstance(value, str):
                value = EmployeeType(value)
            elif field == "status" and isinstance(value, str):
                value = EmployeeStatus(value)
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


def _hours_between(ci, co):
    """Calculate hours between check-in and check-out time strings."""
    if not ci or not co:
        return 0
    try:
        hi, mi = (int(x) for x in ci.split(":"))
        ho, mo = (int(x) for x in co.split(":"))
        minutes = (ho * 60 + mo) - (hi * 60 + mi)
        if minutes < 0:
            minutes += 24 * 60  # overnight shift
        return round(minutes / 60, 2)
    except (ValueError, AttributeError):
        return 0


@router.post("/attendance")
def record_attendance(payload: dict, request: Request, db: Session = Depends(get_db)):
    employee_id = (payload or {}).get("employee_id")
    date_str = (payload or {}).get("date")
    status = (payload or {}).get("status")
    check_in = (payload or {}).get("check_in") or None
    check_out = (payload or {}).get("check_out") or None
    if not employee_id or not date_str or not status:
        raise HTTPException(status_code=400, detail="employee_id, date, status required")
    from datetime import datetime

    att = Attendance(
        employee_id=employee_id,
        date=datetime.fromisoformat(date_str).date(),
        status=status,
        check_in=check_in,
        check_out=check_out,
        hours_worked=_hours_between(check_in, check_out),
    )
    db.add(att)
    _audit(db, request, "employees", "attendance_create", record=att, record_type="attendance",
           new_values={"employee_id": employee_id, "date": date_str, "status": status,
                       "check_in": check_in, "check_out": check_out, "hours_worked": att.hours_worked})
    db.commit()
    return {"status": "recorded", "id": att.id}


@router.post("/employees/{employee_id}/attendance/bulk")
def record_bulk_attendance(
    employee_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
):
    """Mark attendance for multiple days at once.

    Payload: { dates: ["2026-09-01", "2026-09-02", ...], status: "present", check_in, check_out }
    Days already marked are updated (status/hours), not duplicated.
    """
    dates = (payload or {}).get("dates") or []
    status = (payload or {}).get("status")
    check_in = (payload or {}).get("check_in") or None
    check_out = (payload or {}).get("check_out") or None
    if not dates or not status:
        raise HTTPException(status_code=400, detail="dates and status required")

    marked = 0
    updated = 0
    for date_str in dates:
        d = datetime.fromisoformat(date_str).date()
        existing = db.query(Attendance).filter(
            Attendance.employee_id == employee_id,
            Attendance.date == d,
        ).first()
        hours = _hours_between(check_in, check_out)
        if existing:
            existing.status = status
            existing.check_in = check_in
            existing.check_out = check_out
            existing.hours_worked = hours
            updated += 1
        else:
            att = Attendance(
                employee_id=employee_id,
                date=d,
                status=status,
                check_in=check_in,
                check_out=check_out,
                hours_worked=hours,
            )
            db.add(att)
            marked += 1
    db.commit()
    return {"status": "recorded", "marked": marked, "updated": updated}


@router.put("/employees/{employee_id}/attendance/{attendance_id}")
def edit_attendance(
    employee_id: int,
    attendance_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
):
    """Edit one attendance day. Change reason required (affects pay)."""
    att = db.query(Attendance).filter(
        Attendance.id == attendance_id,
        Attendance.employee_id == employee_id,
    ).first()
    if not att:
        raise HTTPException(status_code=404, detail="Attendance record not found")

    reason = _change_reason(request, payload)

    old_values = {
        "status": att.status,
        "check_in": att.check_in,
        "check_out": att.check_out,
        "hours_worked": att.hours_worked,
    }

    if "status" in payload:
        att.status = payload["status"]
    if "check_in" in payload:
        att.check_in = payload["check_in"] or None
    if "check_out" in payload:
        att.check_out = payload["check_out"] or None
    att.hours_worked = _hours_between(att.check_in, att.check_out)

    _audit(
        db, request, "employees", "attendance_edit", record=att, record_type="attendance",
        old_values=old_values,
        new_values={"status": att.status, "check_in": att.check_in, "check_out": att.check_out, "hours_worked": att.hours_worked},
        notes=reason,
    )
    db.commit()
    return {"status": "updated", "id": att.id}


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


@router.post("/leaves/{leave_id}/decide")
def decide_leave(
    leave_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
):
    """Approve or reject a pending leave request. Sets status, approved_by,
    approved_at (IST). Refuses non-pending leaves."""
    leave = db.query(Leave).filter(Leave.id == leave_id).first()
    if not leave:
        raise HTTPException(status_code=404, detail="Leave not found")
    decision = (payload or {}).get("decision")
    if decision not in ("approved", "rejected"):
        raise HTTPException(status_code=400, detail="decision must be 'approved' or 'rejected'")
    if leave.status != "pending":
        raise HTTPException(status_code=409, detail="Leave already decided")
    user, _role = _request_user_and_role(db, request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")
    leave.status = decision
    leave.approved_by = user.id
    leave.approved_at = _ist_wall()
    _audit(db, request, "employees", "leave_decide", record=leave, record_type="leave",
           new_values={"status": decision, "approved_by": user.id})
    db.commit()
    db.refresh(leave)
    return {"status": "recorded", "id": leave.id, "decision": leave.status}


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
            outstanding=amount,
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
        deduction_type = (payload or {}).get("deduction_type") or "other"
        reason = (payload or {}).get("reason")
        advance_id = (payload or {}).get("advance_id")
        if not employee_id or not date_str or amount is None:
            raise HTTPException(status_code=400, detail="employee_id, date, amount required")
        emp = db.query(Employee).filter(Employee.id == employee_id).first()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found")
        adv = None
        if advance_id:
            adv = db.query(EmployeeAdvance).filter(
                EmployeeAdvance.id == advance_id,
                EmployeeAdvance.employee_id == employee_id,
            ).first()
            if not adv:
                raise HTTPException(status_code=404, detail="Advance not found for this employee")
        ded = Deduction(
            employee_id=employee_id,
            advance_id=adv.id if adv else None,
            date=datetime.fromisoformat(date_str),
            amount=amount,
            deduction_type=deduction_type,
            reason=reason,
        )
        db.add(ded)
        # Reduce the advance outstanding by the deduction amount when linked.
        if adv:
            adv.outstanding = max(float(adv.outstanding or 0) - float(amount), 0)
        _audit(db, request, "employees", "deduction_create", record=ded, record_type="deduction",
               new_values={"employee_id": employee_id, "amount": float(amount), "advance_id": advance_id})
        db.commit()
        return {"status": "recorded", "id": ded.id}
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record deduction: {str(e)}")


# Allowances
@router.get("/employee-allowances")
def list_allowances(employee_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(EmployeeAllowance)
    if employee_id:
        q = q.filter(EmployeeAllowance.employee_id == employee_id)
    return q.order_by(EmployeeAllowance.effective_from.desc()).all()


@router.post("/employee-allowances", response_model=EmployeeAllowanceSchema)
def create_allowance(payload: dict, request: Request, db: Session = Depends(get_db)):
    try:
        employee_id = (payload or {}).get("employee_id")
        amount = (payload or {}).get("amount")
        effective_from = (payload or {}).get("effective_from")
        if not employee_id or amount is None or not effective_from:
            raise HTTPException(status_code=400, detail="employee_id, amount, effective_from required")
        emp = db.query(Employee).filter(Employee.id == employee_id).first()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found")
        al = EmployeeAllowance(
            employee_id=employee_id,
            amount=amount,
            type=(payload or {}).get("type") or "fixed",
            effective_from=datetime.fromisoformat(effective_from),
            effective_to=datetime.fromisoformat((payload or {}).get("effective_to")) if (payload or {}).get("effective_to") else None,
            notes=(payload or {}).get("notes"),
        )
        db.add(al)
        _audit(db, request, "employees", "allowance_create", record=al, record_type="employee_allowance",
               new_values={"employee_id": employee_id, "amount": float(amount)})
        db.commit()
        db.refresh(al)
        return al
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record allowance: {str(e)}")


@router.get("/employees/{employee_id}/allowances")
def list_allowances_for_employee(employee_id: int, db: Session = Depends(get_db)):
    return list_allowances(employee_id, db)


# Overtime
@router.get("/overtime")
def list_overtime(employee_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(Overtime)
    if employee_id:
        q = q.filter(Overtime.employee_id == employee_id)
    return q.order_by(Overtime.date.desc()).all()


@router.post("/overtime", response_model=OvertimeSchema)
def record_overtime(payload: dict, request: Request, db: Session = Depends(get_db)):
    try:
        employee_id = (payload or {}).get("employee_id")
        date_str = (payload or {}).get("date")
        hours = (payload or {}).get("hours")
        rate = (payload or {}).get("rate")
        if not employee_id or not date_str or hours is None or rate is None:
            raise HTTPException(status_code=400, detail="employee_id, date, hours, rate required")
        emp = db.query(Employee).filter(Employee.id == employee_id).first()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found")
        h = float(hours)
        r = float(rate)
        ot = Overtime(
            employee_id=employee_id,
            date=datetime.fromisoformat(date_str),
            hours=h,
            rate=r,
            amount=round(h * r, 2),
            notes=(payload or {}).get("notes"),
        )
        db.add(ot)
        _audit(db, request, "employees", "overtime_create", record=ot, record_type="overtime",
               new_values={"employee_id": employee_id, "hours": h, "rate": r, "amount": ot.amount})
        db.commit()
        db.refresh(ot)
        return ot
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record overtime: {str(e)}")


@router.get("/employees/{employee_id}/overtime")
def list_overtime_for_employee(employee_id: int, db: Session = Depends(get_db)):
    return list_overtime(employee_id, db)


# Holidays
@router.get("/holidays")
def list_holidays(
    year: int | None = None,
    month: int | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(Holiday)
    if year is not None:
        from datetime import datetime
        q = q.filter(Holiday.date >= datetime(year, 1, 1), Holiday.date < datetime(year + 1, 1, 1))
    if month is not None and year is not None:
        from datetime import datetime
        q = q.filter(Holiday.date >= datetime(year, month, 1))
        if month == 12:
            q = q.filter(Holiday.date < datetime(year + 1, 1, 1))
        else:
            q = q.filter(Holiday.date < datetime(year, month + 1, 1))
    return q.order_by(Holiday.date.asc()).all()


@router.post("/holidays", response_model=HolidaySchema)
def create_holiday(payload: dict, request: Request, db: Session = Depends(get_db)):
    try:
        date_str = (payload or {}).get("date")
        name = (payload or {}).get("name")
        if not date_str or not name:
            raise HTTPException(status_code=400, detail="date and name required")
        h = Holiday(
            date=datetime.fromisoformat(date_str),
            name=name,
            masa=(payload or {}).get("masa"),
            paksha=(payload or {}).get("paksha"),
            tithi=(payload or {}).get("tithi"),
            vaara=(payload or {}).get("vaara"),
            nakshatra=(payload or {}).get("nakshatra"),
            yoga=(payload or {}).get("yoga"),
            karana=(payload or {}).get("karana"),
            festival_vrata=(payload or {}).get("festival_vrata"),
            muhurat=(payload or {}).get("muhurat"),
            is_auspicious=bool((payload or {}).get("is_auspicious", False)),
            recurrence=(payload or {}).get("recurrence") or "yearly",
            region=(payload or {}).get("region"),
            notes=(payload or {}).get("notes"),
            is_archived=False,
        )
        db.add(h)
        _audit(db, request, "employees", "holiday_create", record=h, record_type="holiday",
               new_values={"date": date_str, "name": name})
        db.commit()
        db.refresh(h)
        return h
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create holiday: {str(e)}")


@router.put("/holidays/{holiday_id}", response_model=HolidaySchema)
def update_holiday(holiday_id: int, payload: dict, request: Request, db: Session = Depends(get_db)):
    h = db.query(Holiday).filter(Holiday.id == holiday_id).first()
    if not h:
        raise HTTPException(status_code=404, detail="Holiday not found")
    data = payload or {}
    if "date" in data and data["date"]:
        h.date = datetime.fromisoformat(data["date"])
    if "name" in data and data["name"]:
        h.name = data["name"]
    if "masa" in data:
        h.masa = data["masa"]
    if "paksha" in data:
        h.paksha = data["paksha"]
    if "tithi" in data:
        h.tithi = data["tithi"]
    if "vaara" in data:
        h.vaara = data["vaara"]
    if "nakshatra" in data:
        h.nakshatra = data["nakshatra"]
    if "yoga" in data:
        h.yoga = data["yoga"]
    if "karana" in data:
        h.karana = data["karana"]
    if "festival_vrata" in data:
        h.festival_vrata = data["festival_vrata"]
    if "muhurat" in data:
        h.muhurat = data["muhurat"]
    if "is_auspicious" in data:
        h.is_auspicious = bool(data["is_auspicious"])
    if "recurrence" in data:
        h.recurrence = data["recurrence"]
    if "region" in data:
        h.region = data["region"]
    if "notes" in data:
        h.notes = data["notes"]
    _audit(db, request, "employees", "holiday_update", record=h, record_type="holiday",
           new_values={"id": holiday_id})
    db.commit()
    db.refresh(h)
    return h


@router.delete("/holidays/{holiday_id}")
def delete_holiday(holiday_id: int, request: Request, db: Session = Depends(get_db)):
    h = db.query(Holiday).filter(Holiday.id == holiday_id).first()
    if not h:
        raise HTTPException(status_code=404, detail="Holiday not found")
    db.delete(h)
    _audit(db, request, "employees", "holiday_delete", record_type="holiday",
           new_values={"id": holiday_id})
    db.commit()
    return {"status": "deleted", "id": holiday_id}


# Employee holidays (assign holidays to employees)
@router.get("/employee-holidays")
def list_employee_holidays(
    employee_id: int | None = None,
    holiday_id: int | None = None,
    db: Session = Depends(get_db),
):
    q = db.query(EmployeeHoliday)
    if employee_id:
        q = q.filter(EmployeeHoliday.employee_id == employee_id)
    if holiday_id:
        q = q.filter(EmployeeHoliday.holiday_id == holiday_id)
    return q.order_by(EmployeeHoliday.created_at.desc()).all()


@router.post("/employee-holidays")
def create_employee_holiday(payload: dict, request: Request, db: Session = Depends(get_db)):
    try:
        employee_id = (payload or {}).get("employee_id")
        holiday_id = (payload or {}).get("holiday_id")
        if not employee_id or not holiday_id:
            raise HTTPException(status_code=400, detail="employee_id and holiday_id required")
        emp = db.query(Employee).filter(Employee.id == employee_id).first()
        if not emp:
            raise HTTPException(status_code=404, detail="Employee not found")
        h = db.query(Holiday).filter(Holiday.id == holiday_id).first()
        if not h:
            raise HTTPException(status_code=404, detail="Holiday not found")
        existing = db.query(EmployeeHoliday).filter(
            EmployeeHoliday.employee_id == employee_id,
            EmployeeHoliday.holiday_id == holiday_id,
        ).first()
        if existing:
            raise HTTPException(status_code=409, detail="Holiday already assigned to employee")
        eh = EmployeeHoliday(
            employee_id=employee_id,
            holiday_id=holiday_id,
            notes=(payload or {}).get("notes"),
        )
        db.add(eh)
        _audit(db, request, "employees", "employee_holiday_create", record=eh,
               record_type="employee_holiday", new_values={"employee_id": employee_id, "holiday_id": holiday_id})
        db.commit()
        db.refresh(eh)
        return eh
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to assign holiday: {str(e)}")


@router.delete("/employee-holidays/{eh_id}")
def delete_employee_holiday(eh_id: int, request: Request, db: Session = Depends(get_db)):
    eh = db.query(EmployeeHoliday).filter(EmployeeHoliday.id == eh_id).first()
    if not eh:
        raise HTTPException(status_code=404, detail="Employee holiday not found")
    db.delete(eh)
    _audit(db, request, "employees", "employee_holiday_delete", record_type="employee_holiday",
           new_values={"id": eh_id})
    db.commit()
    return {"status": "deleted", "id": eh_id}


# Payroll periods (period locking)
@router.get("/payroll-periods")
def list_payroll_periods(db: Session = Depends(get_db)):
    return db.query(PayrollPeriod).order_by(PayrollPeriod.period_month.desc()).all()


@router.post("/payroll-periods")
def create_payroll_period(payload: dict, request: Request, db: Session = Depends(get_db)):
    period_month = (payload or {}).get("period_month")
    status = (payload or {}).get("status") or "open"
    if not period_month:
        raise HTTPException(status_code=400, detail="period_month required")
    existing = db.query(PayrollPeriod).filter(PayrollPeriod.period_month == period_month).first()
    if existing:
        raise HTTPException(status_code=409, detail="Period already exists")
    pp = PayrollPeriod(period_month=period_month, status=status)
    db.add(pp)
    _audit(db, request, "payroll", "period_create", record=pp, record_type="payroll_period",
           new_values={"period_month": period_month, "status": status})
    db.commit()
    db.refresh(pp)
    return pp


@router.post("/payroll-periods/{period_month}/lock")
def lock_payroll_period(period_month: str, request: Request, db: Session = Depends(get_db)):
    pp = db.query(PayrollPeriod).filter(PayrollPeriod.period_month == period_month).first()
    if not pp:
        raise HTTPException(status_code=404, detail="Period not found")
    if pp.status != "open":
        raise HTTPException(status_code=409, detail="Period already locked or paid")
    user, _role = _request_user_and_role(db, request)
    if not user:
        raise HTTPException(status_code=401, detail="Not authenticated")
    pp.status = "locked"
    pp.locked_at = _ist_wall()
    pp.locked_by = user.id
    _audit(db, request, "payroll", "period_lock", record=pp, record_type="payroll_period",
           new_values={"period_month": period_month, "status": "locked"})
    db.commit()
    return {"status": "locked", "period_month": period_month}


# Statutory deductions (PF / ESI / PT / TDS config)
@router.get("/statutory-deductions")
def list_statutory_deductions(employee_id: int | None = None, db: Session = Depends(get_db)):
    q = db.query(StatutoryDeduction)
    if employee_id:
        q = q.filter(
            (StatutoryDeduction.employee_id == employee_id) |
            (StatutoryDeduction.employee_id == None)  # noqa: E711
        )
    return q.order_by(StatutoryDeduction.type.asc()).all()


@router.post("/statutory-deductions")
def create_statutory_deduction(payload: dict, request: Request, db: Session = Depends(get_db)):
    try:
        emp_id = (payload or {}).get("employee_id")
        dtype = (payload or {}).get("type")
        rate = (payload or {}).get("rate")
        applicable_from = (payload or {}).get("applicable_from")
        if not dtype or rate is None or not applicable_from:
            raise HTTPException(status_code=400, detail="type, rate, applicable_from required")
        if emp_id:
            emp = db.query(Employee).filter(Employee.id == emp_id).first()
            if not emp:
                raise HTTPException(status_code=404, detail="Employee not found")
        sd = StatutoryDeduction(
            employee_id=emp_id,
            type=dtype,
            rate=float(rate),
            cap=float((payload or {}).get("cap")) if (payload or {}).get("cap") is not None else None,
            applicable_from=datetime.fromisoformat(applicable_from),
            applicable_to=datetime.fromisoformat((payload or {}).get("applicable_to")) if (payload or {}).get("applicable_to") else None,
        )
        db.add(sd)
        _audit(db, request, "payroll", "statutory_create", record=sd, record_type="statutory_deduction",
               new_values={"employee_id": emp_id, "type": dtype, "rate": float(rate)})
        db.commit()
        db.refresh(sd)
        return sd
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to create statutory deduction: {str(e)}")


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


def _working_days_in_period(start: date, end: date, db: Session) -> int:
    """Working days in a period: Mon-Sat, minus holidays."""
    from datetime import timedelta
    holidays = {h.date.date() for h in db.query(Holiday).filter(
        Holiday.date >= start, Holiday.date <= end, Holiday.is_archived == False  # noqa: E711
    ).all()}
    days = 0
    d = start
    while d <= end:
        if d.weekday() < 6 and d not in holidays:  # Mon-Sat
            days += 1
        d += timedelta(days=1)
    return days


def _statutory_total(emp, gross: float, period_start, period_end, db: Session) -> float:
    """Sum of applicable statutory deductions (PF/ESI/PT/TDS) for one employee."""
    total = 0.0
    rows = db.query(StatutoryDeduction).filter(
        or_(
            StatutoryDeduction.employee_id == emp.id,
            StatutoryDeduction.employee_id == None,  # noqa: E711 global default
        ),
        StatutoryDeduction.applicable_from <= period_end,
        (StatutoryDeduction.applicable_to == None) | (StatutoryDeduction.applicable_to >= period_start),  # noqa: E711
    ).all()
    for sd in rows:
        rate = float(sd.rate or 0)
        cap = float(sd.cap) if sd.cap is not None else float("inf")
        if sd.type == "pt":
            # Professional tax is usually a fixed monthly amount.
            amt = min(rate, cap)
        else:
            # PF / ESI / TDS: percentage of gross.
            amt = min((rate / 100) * gross, cap)
        total += amt
    return round(total, 2)


def _payroll_line_for_employee(emp, period_start, period_end, period_month, db: Session) -> dict:
    """Compute one employee's payroll line for a period. Arithmetic via
    backend/app/services/payroll.py so net is always computed, never typed.

    Pay is prorated by days worked: basic x days_worked / total_days_in_month.
    A daily worker who works 20 days in a 30-day month on a 5,000 salary gets
    5,000 / 30 x 20 = 3,333.33. Holidays count as paid days worked.
    """
    basic = float(emp.salary or 0)

    # Allowances effective at any point in the period.
    emp_allowances = db.query(EmployeeAllowance).filter(
        EmployeeAllowance.employee_id == emp.id,
        EmployeeAllowance.effective_from <= period_end,
        (EmployeeAllowance.effective_to == None) | (EmployeeAllowance.effective_to >= period_start),  # noqa: E711
    ).all()
    total_allowances = sum(float(a.amount or 0) for a in emp_allowances)

    # Overtime worked in the period: hours x rate = amount.
    emp_overtime = db.query(Overtime).filter(
        Overtime.employee_id == emp.id,
        Overtime.date >= period_start,
        Overtime.date <= period_end,
    ).all()
    total_overtime = sum(float(o.amount or 0) for o in emp_overtime)

    # Manual deductions not yet applied.
    emp_deductions = db.query(Deduction).filter(
        Deduction.employee_id == emp.id,
        Deduction.date >= period_start,
        Deduction.date <= period_end,
        Deduction.is_applied == False,
    ).all()
    total_deductions = sum(float(d.amount or 0) for d in emp_deductions)
    deduction_count = len(emp_deductions)

    # Days worked: present + holiday (paid days) in the period.
    days_worked = db.query(Attendance).filter(
        Attendance.employee_id == emp.id,
        Attendance.date >= period_start,
        Attendance.date <= period_end,
        Attendance.status.in_(["present", "holiday"]),
    ).count()

    # Total calendar days in the month (the divisor).
    total_days_in_month = (period_end - period_start).days + 1

    # Prorated basic: basic x days_worked / total_days_in_month.
    prorated_basic = round(basic * days_worked / total_days_in_month, 2) if total_days_in_month > 0 else basic
    lop_amount = round(basic - prorated_basic, 2)

    # Statutory deductions (PF/ESI/PT/TDS) on prorated gross.
    gross = prorated_basic + total_overtime + total_allowances
    statutory_total = _statutory_total(emp, gross, period_start, period_end, db)
    total_deductions += statutory_total

    # Advance outstanding.
    emp_advances = db.query(EmployeeAdvance).filter(
        EmployeeAdvance.employee_id == emp.id,
        EmployeeAdvance.outstanding > 0,
    ).all()
    total_advances_outstanding = sum(float(a.outstanding or 0) for a in emp_advances)

    # Formula: prorated_basic + overtime + allowances - deductions - statutory,
    # then cap advance recovery so net never goes below zero.
    computed = _pay.compute_net(prorated_basic + total_overtime, total_allowances, total_deductions)
    net_before_recovery = float(computed["net_pay"])
    recovery = _pay.plan_recovery(total_advances_outstanding, max(net_before_recovery, 0))
    advance_recovered = float(recovery["advance_recovered"])
    net_pay = net_before_recovery - advance_recovered

    # Attendance summary.
    att_rows = db.query(Attendance).filter(
        Attendance.employee_id == emp.id,
        Attendance.date >= period_start,
        Attendance.date <= period_end,
    ).all()
    marked = len(att_rows)
    present = sum(1 for a in att_rows if a.status == "present")
    absent = sum(1 for a in att_rows if a.status == "absent")
    holiday = sum(1 for a in att_rows if a.status == "holiday")

    # Already-paid check.
    already_paid = db.query(SalaryPayment).filter(
        SalaryPayment.employee_id == emp.id,
        SalaryPayment.period_month == period_month,
        SalaryPayment.is_archived == False,  # noqa: E711
    ).first()

    return {
        "employee_id": emp.id,
        "name": emp.name,
        "employee_code": emp.employee_id,
        "designation": emp.designation,
        "department": emp.department,
        "basic": basic,
        "prorated_basic": prorated_basic,
        "days_worked": days_worked,
        "total_days_in_month": total_days_in_month,
        "allowances": total_allowances,
        "overtime": total_overtime,
        "lop": lop_amount,
        "deductions": total_deductions,
        "deduction_count": deduction_count,
        "statutory_deductions": statutory_total,
        "advance_outstanding_before": total_advances_outstanding,
        "advance_recovered": advance_recovered,
        "advance_carry_forward": recovery["carry_forward"],
        "advance_outstanding_after": float(recovery["advance_outstanding_after"]),
        "net_pay": net_pay,
        "attendance": {
            "marked_days": marked,
            "present": present,
            "absent": absent,
            "holiday": holiday,
            "days_worked": days_worked,
        },
        "already_paid": bool(already_paid),
        "paid_net": float(already_paid.net_pay or 0) if already_paid else 0,
    }


@router.get("/payroll/preview")
def payroll_preview(period: str | None = None, db: Session = Depends(get_db)):
    """Preview payroll for a period without creating records. Returns
    {period, lines: [...], totals: {net_pay}} matching the frontend payroll
    preview contract. Arithmetic is delegated to backend/app/services/payroll.py
    so net is always computed, never typed."""
    from datetime import date, datetime
    try:
        period_month = _pay.normalise_period(period) if period else _pay.period_for_date()
    except _pay.PayrollError as e:
        raise HTTPException(status_code=400, detail=str(e))
    period_start, period_end = _pay.period_bounds(period_month)

    employees = db.query(Employee).filter(
        Employee.status == EmployeeStatus.ACTIVE,
        Employee.is_archived == False,
    ).all()

    lines = []
    for emp in employees:
        line = _payroll_line_for_employee(emp, period_start, period_end, period_month, db)
        lines.append(line)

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
    SalaryPayment records. Arithmetic is delegated to backend/app/services/payroll.py.
    fall back to the current month if no period is given."""
    payload = body or {}
    employee_ids = payload.get("employee_ids")  # optional: specific employees

    # Period from query parameter or body
    if not period:
        period = payload.get("period")
    try:
        period_month = _pay.normalise_period(period) if period else _pay.period_for_date()
    except _pay.PayrollError as e:
        raise HTTPException(status_code=400, detail=str(e))
    period_start, period_end = _pay.period_bounds(period_month)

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

    # Period locking: refuse to run payroll on a locked period.
    pp = db.query(PayrollPeriod).filter(PayrollPeriod.period_month == period_month).first()
    if pp and pp.status != "open":
        raise HTTPException(
            status_code=409,
            detail=f"Payroll period {period_month} is {pp.status}. Cannot run payroll on a locked period.",
        )

    created = []
    for emp in employees:
        line = _payroll_line_for_employee(emp, period_start, period_end, period_month, db)

        # Skip employees already paid for this period.
        if line["already_paid"]:
            continue

        payment = SalaryPayment(
            employee_id=emp.id,
            payment_date=_ist_wall(),
            period_month=period_month,
            basic_salary=line["basic"],
            allowances=line["allowances"],
            overtime=line["overtime"],
            deductions=line["deductions"],
            advance_recovered=line["advance_recovered"],
            lop=line["lop"],
            statutory_deductions=line["statutory_deductions"],
            net_pay=line["net_pay"],
            payment_mode="bank",
        )
        db.add(payment)

        # Mark manual deductions as applied so they are not double-counted.
        emp_deductions = db.query(Deduction).filter(
            Deduction.employee_id == emp.id,
            Deduction.date >= period_start,
            Deduction.date <= period_end,
            Deduction.is_applied == False,
        ).all()
        for d in emp_deductions:
            d.is_applied = True
            d.applied_in = period_month

        # Reduce advance outstanding by what was recovered this period.
        remaining = line["advance_recovered"]
        emp_advances = db.query(EmployeeAdvance).filter(
            EmployeeAdvance.employee_id == emp.id,
            EmployeeAdvance.outstanding > 0,
        ).all()
        for a in emp_advances:
            if remaining <= 0:
                break
            take = min(remaining, float(a.outstanding or 0))
            a.outstanding = float(a.outstanding or 0) - take
            remaining -= take

        created.append(payment)

    # Lock the period after a successful run so it cannot be re-run.
    if pp:
        pp.status = "locked"
        pp.locked_at = _ist_wall()
        user, _role = _request_user_and_role(db, request)
        pp.locked_by = user.id if user else None

    db.commit()

    _audit(db, request, "payroll", "run", record_type="payroll_run", new_values={"period": period, "period_month": period_month, "count": len(created)})

    return {
        "paid": [{"id": p.id, "employee_id": p.employee_id, "net": float(p.net_pay or 0)} for p in created],
        "total_net": sum(float(p.net_pay or 0) for p in created),
        "skipped_already_paid": skipped,
        "period_locked": pp.status if pp else "no_period_row",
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


@router.get("/payroll/payslip/{payment_id}")
def payslip_pdf(payment_id: int, db: Session = Depends(get_db)):
    """Generate a payslip PDF for one salary payment."""
    pay = db.query(SalaryPayment).filter(SalaryPayment.id == payment_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payroll payment not found")
    emp = db.query(Employee).filter(Employee.id == pay.employee_id).first()
    headers = ["Field", "Amount (₹)"]
    rows = [
        ["Employee", emp.name if emp else "—"],
        ["Employee ID", emp.employee_id if emp else "—"],
        ["Period", pay.period_month or "—"],
        ["Basic", pay.basic_salary or 0],
        ["Overtime", pay.overtime or 0],
        ["Allowances", pay.allowances or 0],
        ["LOP (loss of pay)", pay.lop or 0],
        ["Deductions", pay.deductions or 0],
        ["Statutory (PF/ESI/PT/TDS)", pay.statutory_deductions or 0],
        ["Advance recovered", pay.advance_recovered or 0],
        ["Net pay", pay.net_pay or 0],
    ]
    pdf_bytes = _pdf.render_table_pdf(
        f"Payslip - {emp.name if emp else pay.employee_id} - {pay.period_month}",
        headers,
        rows,
        subtitle=f"Payment date: {pay.payment_date}",
        orientation="portrait",
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="payslip_{pay.period_month}_{pay.employee_id}.pdf"'},
    )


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