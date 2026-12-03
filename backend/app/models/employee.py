import enum

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SQLEnum
from sqlalchemy.orm import relationship

from backend.app.core.database import Base, _ist_wall


class EmployeeStatus(str, enum.Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"
    ON_LEAVE = "on_leave"


class EmployeeType(str, enum.Enum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    CONTRACTOR = "contractor"


class Employee(Base):
    __tablename__ = "employees"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(String(50), unique=True, index=True, nullable=False)
    name = Column(String(100), nullable=False)
    email = Column(String(100), unique=True, index=True, nullable=True)
    phone = Column(String(15), nullable=True)
    address = Column(Text, nullable=True)
    employee_type = Column(SQLEnum(EmployeeType), nullable=False)
    status = Column(SQLEnum(EmployeeStatus), default=EmployeeStatus.ACTIVE)
    designation = Column(String(100), nullable=True)
    department = Column(String(100), nullable=True)
    joining_date = Column(DateTime(timezone=True), nullable=True)
    salary = Column(Numeric(15, 2), default=0)
    bank_account_no = Column(String(50), nullable=True)
    ifsc_code = Column(String(11), nullable=True)
    pan_no = Column(String(10), nullable=True)
    aadhaar_no = Column(String(12), nullable=True)
    emergency_contact = Column(String(15), nullable=True)
    emergency_name = Column(String(100), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    updated_at = Column(DateTime(timezone=True), onupdate=_ist_wall)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    is_archived = Column(Boolean, default=False, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    archived_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    attendance = relationship("Attendance", back_populates="employee", cascade="all, delete-orphan")
    leaves = relationship("Leave", back_populates="employee", cascade="all, delete-orphan")
    salary_payments = relationship(
        "SalaryPayment", back_populates="employee", cascade="all, delete-orphan"
    )
    advances = relationship(
        "EmployeeAdvance", back_populates="employee", cascade="all, delete-orphan"
    )
    deductions = relationship("Deduction", back_populates="employee", cascade="all, delete-orphan")
    allowances = relationship("EmployeeAllowance", back_populates="employee", cascade="all, delete-orphan")
    overtime = relationship("Overtime", back_populates="employee", cascade="all, delete-orphan")
    statutory_deductions = relationship("StatutoryDeduction", back_populates="employee", cascade="all, delete-orphan")
    employee_holidays = relationship("EmployeeHoliday", back_populates="employee", cascade="all, delete-orphan")


class Attendance(Base):
    """One attendance mark per employee per day.

    UNIQUE(employee_id, date) because the natural failure mode of a paper
    register is the same day being entered twice, which silently double-counts
    in every attendance report. Re-marking a day is an update, not a new row.
    """

    __tablename__ = "attendance"
    __table_args__ = (UniqueConstraint("employee_id", "date", name="uq_attendance_employee_date"),)

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    date = Column(DateTime(timezone=True), nullable=False)
    check_in = Column(String(10), nullable=True)
    check_out = Column(String(10), nullable=True)
    hours_worked = Column(Numeric(5, 2), default=0)
    status = Column(String(20), default="present")
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)

    employee = relationship("Employee", back_populates="attendance")


class Leave(Base):
    __tablename__ = "leaves"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    start_date = Column(DateTime(timezone=True), nullable=False)
    end_date = Column(DateTime(timezone=True), nullable=False)
    leave_type = Column(String(30), nullable=False)  # casual, sick, earned, etc.
    days = Column(Numeric(5, 2), nullable=False)
    reason = Column(Text, nullable=True)
    status = Column(String(20), default="pending")
    approved_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    approved_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)

    employee = relationship("Employee", back_populates="leaves")


class SalaryPayment(Base):
    """One month's pay for one employee.

    `period_month` ('2026-09') is what makes this a payroll record rather than
    an anonymous payment, and UNIQUE(employee_id, period_month) is what makes it
    impossible to pay the same month twice. The easiest and most expensive
    mistake in a payroll system is a duplicate run, and a check in the request
    handler can be raced; a constraint cannot.

    net_pay is COMPUTED by services/payroll.py and stored so the historical
    register cannot change when a rate or an advance balance later moves.
    A supplied net that disagrees with the formula is refused.
    """

    __tablename__ = "salary_payments"
    __table_args__ = (
        UniqueConstraint("employee_id", "period_month", name="uq_salary_payment_period"),
    )

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    payment_date = Column(DateTime(timezone=True), nullable=False)
    # YYYY-MM. Added because the original table had no period at all, which
    # made "which month was this for?" unanswerable and double-payment easy.
    period_month = Column(String(7), nullable=True, index=True)
    basic_salary = Column(Numeric(15, 2), default=0)
    allowances = Column(Numeric(15, 2), default=0)
    overtime = Column(Numeric(15, 2), default=0)
    deductions = Column(Numeric(15, 2), default=0)
    # Advance recovered this period, kept apart from `deductions` so a reader
    # can tell a salary advance from a fine.
    advance_recovered = Column(Numeric(15, 2), default=0)
    lop = Column(Numeric(15, 2), default=0)
    statutory_deductions = Column(Numeric(15, 2), default=0)
    net_pay = Column(Numeric(15, 2), default=0)
    # Cash / bank / UPI, matching the other financial tables.
    payment_mode = Column(String(30), default="bank")
    notes = Column(Text, nullable=True)
    is_archived = Column(Boolean, default=False, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    archived_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee = relationship("Employee", back_populates="salary_payments")


class EmployeeAdvance(Base):
    __tablename__ = "employee_advances"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    advance_amount = Column(Numeric(15, 2), default=0)
    given_date = Column(DateTime(timezone=True), nullable=False)
    return_date = Column(DateTime(timezone=True), nullable=True)
    outstanding = Column(Numeric(15, 2), default=0)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)

    employee = relationship("Employee", back_populates="advances")
    deductions = relationship("Deduction", back_populates="advance")


class Deduction(Base):
    """A deduction against one employee's pay for one period.

    `period_month` links a deduction to the payroll run that applied it, so a
    figure cannot be deducted twice across runs and the run can show what it
    took and why. `advance_id` links a deduction to a specific advance being
    recovered, so the outstanding balance of that advance can be tracked.
    """

    __tablename__ = "deductions"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    advance_id = Column(Integer, ForeignKey("employee_advances.id"), nullable=True)
    deduction_type = Column(String(30), nullable=False)  # tax, fine, advance, other
    amount = Column(Numeric(15, 2), default=0)
    date = Column(DateTime(timezone=True), nullable=False)
    period_month = Column(String(7), nullable=True, index=True)
    reason = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)
    # A deduction consumed by a payroll run is kept but marked, rather than
    # deleted, so the register still explains itself.
    is_applied = Column(Boolean, default=False, nullable=False)
    applied_in = Column(String(7), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee = relationship("Employee", back_populates="deductions")
    advance = relationship("EmployeeAdvance", back_populates="deductions")


class EmployeeAllowance(Base):
    """A recurring or one-off allowance paid to one employee (e.g. transport,
    house rent, attendance bonus). `effective_from`/`effective_to` define the
    window in which it applies to payroll; rows outside the window are ignored
    by the payroll run, so an allowance can be pre-dated or ended without
    deleting history."""

    __tablename__ = "employee_allowances"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    amount = Column(Numeric(15, 2), default=0, nullable=False)
    type = Column(String(30), nullable=False, default="fixed")  # fixed | variable
    effective_from = Column(DateTime(timezone=True), nullable=False)
    effective_to = Column(DateTime(timezone=True), nullable=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee = relationship("Employee", back_populates="allowances")


class Overtime(Base):
    """Overtime worked by one employee on one date. `hours` × `rate` = `amount`.
    The payroll run adds overtime to gross so it is paid alongside salary."""

    __tablename__ = "overtime"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False)
    date = Column(DateTime(timezone=True), nullable=False)
    hours = Column(Numeric(5, 2), default=0, nullable=False)
    rate = Column(Numeric(10, 2), default=0, nullable=False)
    amount = Column(Numeric(15, 2), default=0, nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee = relationship("Employee", back_populates="overtime")


class Holiday(Base):
    """A company holiday with full Hindu Panchanga details.

    All fields except date/name come from a panchang source or manual yearly
    entry - the app does not compute tithi, nakshatra, yoga, karana, muhurat
    etc. astronomically.
    """

    __tablename__ = "holidays"

    id = Column(Integer, primary_key=True, index=True)
    date = Column(DateTime(timezone=True), nullable=False, index=True)
    name = Column(String(200), nullable=False)
    # Hindu lunar calendar
    masa = Column(String(50), nullable=True)        # e.g. Chaitra, Vaishakha
    paksha = Column(String(20), nullable=True)      # Shukla / Krishna
    tithi = Column(String(100), nullable=True)      # e.g. Pratipada, Purnima
    # Five Angas of Panchanga
    vaara = Column(String(30), nullable=True)       # e.g. Sunday, Monday
    nakshatra = Column(String(100), nullable=True)  # e.g. Ashwini, Bharani
    yoga = Column(String(100), nullable=True)       # e.g. Vishkamba, Preeti
    karana = Column(String(100), nullable=True)     # e.g. Bava, Balava
    # Festival / observance
    festival_vrata = Column(String(200), nullable=True)  # e.g. Diwali, Ekadashi
    muhurat = Column(String(200), nullable=True)    # auspicious window
    is_auspicious = Column(Boolean, default=False, nullable=False)
    recurrence = Column(String(30), nullable=True, default="yearly")
    region = Column(String(100), nullable=True)  # e.g. "National", "Maharashtra"
    notes = Column(Text, nullable=True)
    is_archived = Column(Boolean, default=False, nullable=False)
    archived_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee_holidays = relationship("EmployeeHoliday", back_populates="holiday")

    __table_args__ = (
        UniqueConstraint("date", name="uq_holiday_date"),
    )


class EmployeeHoliday(Base):
    """Assigns holidays to specific employees. An employee can observe multiple
    holidays, and a holiday can apply to multiple employees. This links the
    company holiday calendar to individual employee calendars."""

    __tablename__ = "employee_holidays"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=False, index=True)
    holiday_id = Column(Integer, ForeignKey("holidays.id"), nullable=False, index=True)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    __table_args__ = (
        UniqueConstraint("employee_id", "holiday_id", name="uq_employee_holiday"),
    )

    employee = relationship("Employee", back_populates="employee_holidays")
    holiday = relationship("Holiday", back_populates="employee_holidays")


class PayrollPeriod(Base):
    """A locked payroll period. Once a period is locked (after a payroll run),
    no further runs or edits are allowed for that period. UNIQUE(period_month)
    prevents double-payment at the database level."""

    __tablename__ = "payroll_periods"

    id = Column(Integer, primary_key=True, index=True)
    period_month = Column(String(7), nullable=False, unique=True, index=True)  # YYYY-MM
    status = Column(String(20), default="open")  # open | locked | paid
    locked_at = Column(DateTime(timezone=True), nullable=True)
    locked_by = Column(Integer, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    updated_at = Column(DateTime(timezone=True), onupdate=_ist_wall)


class StatutoryDeduction(Base):
    """Statutory deduction configuration per employee or global.

    type: pf | esi | pt | tds
    rate: percentage rate (e.g. 12 for PF = 12%)
    cap: maximum monthly amount (NULL = no cap)
    applicable_from/to: effective window
    employee_id: NULL means global default for all employees"""

    __tablename__ = "statutory_deductions"

    id = Column(Integer, primary_key=True, index=True)
    employee_id = Column(Integer, ForeignKey("employees.id"), nullable=True)
    type = Column(String(20), nullable=False)  # pf | esi | pt | tds
    rate = Column(Numeric(6, 2), default=0, nullable=False)
    cap = Column(Numeric(15, 2), nullable=True)
    applicable_from = Column(DateTime(timezone=True), nullable=False)
    applicable_to = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_ist_wall)
    created_by = Column(Integer, ForeignKey("users.id"), nullable=True)

    employee = relationship("Employee", back_populates="statutory_deductions")
