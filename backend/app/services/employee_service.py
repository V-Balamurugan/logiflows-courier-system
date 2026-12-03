from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List, Optional
import uuid
import secrets
from sqlalchemy.orm import Session
from fastapi import HTTPException, status
import jwt

from app.models.assignment import DeliveryAssignment
from app.models.branch import Branch
from app.models.custody import CustodyScan
from app.models.enums import AssignmentStatus, RouteStatus, UserRole
from app.models.revoked_token import RevokedToken
from app.models.route import DeliveryRoute
from app.models.user import AccountInvitation, User
from app.core.security import get_password_hash, decode_token
from app.core.config import settings
from app.services.audit_service import record_audit_log
from app.schemas.user import (
    EmployeeCreate,
    EmployeeUpdate,
    EmployeeWorkloadResponse,
    EmployeeInviteResponse,
    AcceptInviteRequest,
    EmployeeDashboardResponse
)

ROLE_RANK = {
    UserRole.SUPER_ADMIN: 4,
    UserRole.ORG_ADMIN: 3,
    UserRole.BRANCH_MANAGER: 2,
    UserRole.DELIVERY_AGENT: 1,
    UserRole.CUSTOMER: 0,
}


class EmployeeService:
    @staticmethod
    def create_employee(
        db: Session,
        current_user: User,
        data: EmployeeCreate,
        scoped_org_id: Optional[int] = None,
    ) -> User:
        caller_rank = ROLE_RANK.get(current_user.role, 0)
        target_rank = ROLE_RANK.get(data.role, 0)

        # Acceptance: Only an authorized role can assign roles, and never above or equal to its own privilege level
        if current_user.role != UserRole.SUPER_ADMIN and target_rank >= caller_rank:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Privilege ceiling violation: Role '{current_user.role.value}' cannot assign role '{data.role.value}'"
            )

        org_id = (
            (scoped_org_id or data.organization_id or 1)
            if current_user.role == UserRole.SUPER_ADMIN
            else current_user.organization_id
        )

        # Branch managers can only add delivery agents to their own branch
        if current_user.role == UserRole.BRANCH_MANAGER:
            if data.role != UserRole.DELIVERY_AGENT:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Branch Managers can only onboard Delivery Agents"
                )
            data.branch_id = current_user.branch_id

        clean_email = data.email.strip().lower()
        existing = db.query(User).filter(User.email == clean_email).first()
        if existing:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="User with this email already exists"
            )

        raw_password = data.password or secrets.token_urlsafe(16)

        new_emp = User(
            email=clean_email,
            hashed_password=get_password_hash(raw_password),
            full_name=data.full_name.strip(),
            phone=data.phone.strip() if data.phone else None,
            role=data.role,
            employee_code=data.employee_code.strip().upper() if data.employee_code else None,
            designation=data.designation.strip() if data.designation else data.role.value.replace("_", " ").title(),
            department=data.department.strip() if data.department else None,
            availability_status=data.availability_status or "AVAILABLE",
            shift_start=data.shift_start,
            shift_end=data.shift_end,
            organization_id=org_id,
            branch_id=data.branch_id,
            is_active=True,
            source_type=data.source_type,
            verification_status=data.verification_status,
            is_demo=data.is_demo,
        )
        db.add(new_emp)
        db.flush()
        record_audit_log(
            db,
            action="EMPLOYEE_CREATED",
            resource_type="EMPLOYEE",
            resource_id=str(new_emp.id),
            actor=current_user,
            organization_id=new_emp.organization_id,
            details={"email": new_emp.email, "role": new_emp.role.value, "branch_id": new_emp.branch_id},
        )
        db.commit()
        db.refresh(new_emp)
        return new_emp

    @staticmethod
    def list_employees(
        db: Session,
        current_user: User,
        branch_id: Optional[int] = None,
        role: Optional[UserRole] = None,
        is_active: Optional[bool] = None,
        search: Optional[str] = None,
        designation: Optional[str] = None,
        availability_status: Optional[str] = None,
        scoped_org_id: Optional[int] = None,
    ) -> List[User]:
        query = db.query(User).filter(
            User.role.in_([UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER, UserRole.DELIVERY_AGENT])
        )

        if current_user.role == UserRole.SUPER_ADMIN:
            if scoped_org_id:
                query = query.filter(User.organization_id == scoped_org_id)
        else:
            query = query.filter(User.organization_id == current_user.organization_id)

        if current_user.role == UserRole.BRANCH_MANAGER:
            query = query.filter(User.branch_id == current_user.branch_id)
        elif branch_id:
            query = query.filter(User.branch_id == branch_id)

        if role:
            query = query.filter(User.role == role)
        if is_active is not None:
            query = query.filter(User.is_active == is_active)
        if designation:
            query = query.filter(User.designation.ilike(f"%{designation.strip()}%"))
        if availability_status:
            query = query.filter(User.availability_status == availability_status.strip().upper())
        if search:
            pat = f"%{search.strip()}%"
            query = query.filter(
                (User.full_name.ilike(pat))
                | (User.email.ilike(pat))
                | (User.employee_code.ilike(pat))
                | (User.designation.ilike(pat))
            )

        return query.order_by(User.full_name.asc()).limit(100).all()

    @staticmethod
    def get_employee(db: Session, current_user: User, employee_id: int) -> User:
        emp = db.query(User).filter(User.id == employee_id).first()
        if not emp or emp.role == UserRole.CUSTOMER:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

        if current_user.role != UserRole.SUPER_ADMIN and emp.organization_id != current_user.organization_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

        if current_user.role == UserRole.BRANCH_MANAGER and emp.branch_id != current_user.branch_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

        return emp

    @staticmethod
    def update_employee(db: Session, current_user: User, employee_id: int, data: EmployeeUpdate) -> User:
        emp = EmployeeService.get_employee(db, current_user, employee_id)
        caller_rank = ROLE_RANK.get(current_user.role, 0)
        target_current_rank = ROLE_RANK.get(emp.role, 0)

        # Cannot modify an employee whose current role is equal or higher (except Super Admin)
        if current_user.role != UserRole.SUPER_ADMIN and target_current_rank >= caller_rank:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Privilege ceiling violation: Cannot modify employee with role '{emp.role.value}'"
            )

        # Cannot elevate an employee to a role equal or higher than caller
        if data.role is not None:
            new_rank = ROLE_RANK.get(data.role, 0)
            if current_user.role != UserRole.SUPER_ADMIN and new_rank >= caller_rank:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=f"Privilege ceiling violation: Role '{current_user.role.value}' cannot assign role '{data.role.value}'"
                )

        if current_user.role == UserRole.BRANCH_MANAGER and current_user.branch_id:
            if data.branch_id is not None and data.branch_id != current_user.branch_id:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Branch Managers cannot reassign employees to another branch",
                )

        # If deactivating, employee is locked out immediately
        if data.is_active is False:
            emp.is_active = False

        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(emp, key, value)

        record_audit_log(
            db,
            action="EMPLOYEE_UPDATED",
            resource_type="EMPLOYEE",
            resource_id=str(emp.id),
            actor=current_user,
            organization_id=emp.organization_id,
            details={"email": emp.email, "role": emp.role.value, "is_active": emp.is_active},
        )
        db.commit()
        db.refresh(emp)
        return emp

    @staticmethod
    def set_employee_active(db: Session, current_user: User, employee_id: int, is_active: bool) -> User:
        emp = EmployeeService.get_employee(db, current_user, employee_id)
        caller_rank = ROLE_RANK.get(current_user.role, 0)
        if current_user.role != UserRole.SUPER_ADMIN and ROLE_RANK.get(emp.role, 0) >= caller_rank:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient privileges")

        if not is_active:
            active_assign = (
                db.query(DeliveryAssignment.id)
                .filter(
                    DeliveryAssignment.employee_id == emp.id,
                    DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS]),
                )
                .count()
            )
            active_routes = (
                db.query(DeliveryRoute.id)
                .filter(
                    DeliveryRoute.driver_id == emp.id,
                    DeliveryRoute.status.in_([RouteStatus.DISPATCHED, RouteStatus.IN_PROGRESS]),
                )
                .count()
            )
            if active_assign > 0 or active_routes > 0:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Cannot deactivate employee with active assignments or in-progress routes",
                )
            emp.is_active = False
            emp.availability_status = "OFF_DUTY"
            emp.tokens_valid_after = datetime.now(timezone.utc)
        else:
            emp.is_active = True
            if (emp.availability_status or "").upper() == "OFF_DUTY":
                emp.availability_status = "AVAILABLE"

        record_audit_log(
            db,
            action="EMPLOYEE_ACTIVATED" if is_active else "EMPLOYEE_DEACTIVATED",
            resource_type="EMPLOYEE",
            resource_id=str(emp.id),
            actor=current_user,
            organization_id=emp.organization_id,
            details={"email": emp.email, "is_active": is_active},
        )
        db.commit()
        db.refresh(emp)
        return emp

    @staticmethod
    def delete_employee(db: Session, current_user: User, employee_id: int) -> Dict[str, Any]:
        emp = EmployeeService.get_employee(db, current_user, employee_id)
        if current_user.id == emp.id:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot delete your own active session account")
        caller_rank = ROLE_RANK.get(current_user.role, 0)
        if current_user.role != UserRole.SUPER_ADMIN and ROLE_RANK.get(emp.role, 0) >= caller_rank:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Insufficient privileges")

        hist_assign = db.query(DeliveryAssignment.id).filter(DeliveryAssignment.employee_id == emp.id).count()
        hist_routes = db.query(DeliveryRoute.id).filter(DeliveryRoute.driver_id == emp.id).count()
        hist_custody = db.query(CustodyScan.id).filter(CustodyScan.scanned_by_id == emp.id).count()
        managed_branches = db.query(Branch.id).filter(Branch.manager_id == emp.id).count()
        if any([hist_assign, hist_routes, hist_custody, managed_branches]):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Cannot hard-delete employee with operational history "
                    f"({hist_assign} assignments, {hist_routes} routes, {hist_custody} custody scans, {managed_branches} managed branches). "
                    f"Suspend/deactivate the account instead."
                ),
            )

        db.query(AccountInvitation).filter(AccountInvitation.user_id == emp.id).delete()
        eid, email, org_id = emp.id, emp.email, emp.organization_id
        db.delete(emp)
        record_audit_log(
            db,
            action="EMPLOYEE_DELETED",
            resource_type="EMPLOYEE",
            resource_id=str(eid),
            actor=current_user,
            organization_id=org_id,
            details={"email": email},
        )
        db.commit()
        return {"id": eid, "deleted": True, "message": f"Employee account {email} deleted cleanly."}

    @staticmethod
    def create_employee_invite(db: Session, current_user: User, employee_id: int) -> EmployeeInviteResponse:
        """
        Generates a one-time cryptographic invitation link for secure credential provisioning.
        No plaintext password is created, displayed, or emailed.
        """
        emp = EmployeeService.get_employee(db, current_user, employee_id)

        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(hours=24)
        jti = uuid.uuid4().hex

        payload = {
            "sub": str(emp.id),
            "email": emp.email,
            "type": "invite",
            "jti": jti,
            "exp": int(expires_at.timestamp())
        }
        token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
        inv = AccountInvitation(
            user_id=emp.id,
            email=emp.email,
            token_jti=jti,
            purpose="INVITE",
            invited_by_id=current_user.id,
            expires_at=expires_at,
        )
        db.add(inv)
        db.commit()

        return EmployeeInviteResponse(
            employee_id=emp.id,
            email=emp.email,
            invite_token=token,
            invite_url=f"/set-password?token={token}",
            expires_at=expires_at,
            message="One-time invitation token generated. Send this link to the employee to set their credentials."
        )

    @staticmethod
    def accept_employee_invite(db: Session, req: AcceptInviteRequest) -> dict:
        """
        Validates the one-time invite token, sets employee password, and blacklists the token.
        """
        try:
            payload = decode_token(req.invite_token)
        except Exception:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid or expired invitation token"
            )

        if payload.get("type") not in {"invite", "password_reset"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Token is not an invitation token"
            )

        jti = payload.get("jti")
        if jti:
            revoked = db.query(RevokedToken).filter(RevokedToken.jti == jti).first()
            if revoked:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invitation link has already been used"
                )

        user_id = int(payload.get("sub"))
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Employee account not found"
            )

        now = datetime.now(timezone.utc)
        user.hashed_password = get_password_hash(req.new_password)
        user.email_verified = True
        user.is_active = True
        user.must_change_password = False

        if jti:
            inv_row = db.query(AccountInvitation).filter(AccountInvitation.token_jti == jti).first()
            if inv_row:
                inv_row.accepted_at = now
            exp = payload.get("exp")
            expires_at = datetime.fromtimestamp(exp, tz=timezone.utc) if exp else now + timedelta(days=1)
            revoked_record = RevokedToken(
                jti=jti,
                token_type="invite",
                user_id=user.id,
                expires_at=expires_at,
                revocation_reason="Invite accepted and consumed"
            )
            db.add(revoked_record)

        db.commit()
        return {"message": "Password configured successfully. You may now sign in."}

    @staticmethod
    def get_employee_workload(db: Session, current_user: User, employee_id: int) -> EmployeeWorkloadResponse:
        emp = EmployeeService.get_employee(db, current_user, employee_id)

        active_count = db.query(DeliveryAssignment).filter(
            DeliveryAssignment.employee_id == employee_id,
            DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS])
        ).count()

        completed_count = db.query(DeliveryAssignment).filter(
            DeliveryAssignment.employee_id == employee_id,
            DeliveryAssignment.status == AssignmentStatus.COMPLETED
        ).count()

        return EmployeeWorkloadResponse(
            employee_id=emp.id,
            full_name=emp.full_name,
            role=emp.role,
            active_assignments_count=active_count,
            completed_assignments_count=completed_count
        )

    @staticmethod
    def get_employee_dashboard(db: Session, current_user: User, employee_id: int) -> EmployeeDashboardResponse:
        emp = EmployeeService.get_employee(db, current_user, employee_id)

        active_count = db.query(DeliveryAssignment).filter(
            DeliveryAssignment.employee_id == employee_id,
            DeliveryAssignment.status.in_([AssignmentStatus.ASSIGNED, AssignmentStatus.IN_PROGRESS])
        ).count()

        completed_count = db.query(DeliveryAssignment).filter(
            DeliveryAssignment.employee_id == employee_id,
            DeliveryAssignment.status == AssignmentStatus.COMPLETED
        ).count()

        failed_count = db.query(DeliveryAssignment).filter(
            DeliveryAssignment.employee_id == employee_id,
            DeliveryAssignment.status == AssignmentStatus.FAILED
        ).count()

        return EmployeeDashboardResponse(
            employee_id=emp.id,
            full_name=emp.full_name,
            email=emp.email,
            role=emp.role,
            branch_id=emp.branch_id,
            is_active=emp.is_active,
            active_assignments_count=active_count,
            completed_assignments_count=completed_count,
            failed_assignments_count=failed_count
        )
