from datetime import datetime, timezone
import secrets
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from app.core.security import get_password_hash
from app.models.ecosystem import Invoice
from app.models.user import AccountInvitation, CustomerProfile, User
from app.models.parcel import Parcel
from app.models.enums import UserRole
from app.schemas.auth import CustomerProfileUpdateRequest
from app.schemas.user import CustomerAdminCreate, CustomerAdminUpdate
from app.services.audit_service import record_audit_log


class CustomerService:
    @staticmethod
    def _ensure_customer_scope(db: Session, current_user: User, customer: User) -> None:
        if current_user.role == UserRole.CUSTOMER:
            if current_user.id != customer.id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
            return
        if current_user.role != UserRole.SUPER_ADMIN:
            if not current_user.organization_id or not current_user.organization:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
            org_branch_ids = [b.id for b in current_user.organization.branches]
            has_parcel = (
                db.query(Parcel.id)
                .filter(
                    Parcel.customer_id == customer.id,
                    (Parcel.origin_branch_id.in_(org_branch_ids)) | (Parcel.dest_branch_id.in_(org_branch_ids)),
                )
                .first()
                if org_branch_ids
                else None
            )
            if not has_parcel and customer.organization_id != current_user.organization_id:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")

    @staticmethod
    def create_customer_admin(db: Session, current_user: User, data: CustomerAdminCreate) -> User:
        if current_user.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff privilege required")
        clean_email = data.email.strip().lower()
        if db.query(User).filter(User.email == clean_email).first():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User with this email already exists")

        raw_pw = data.password or secrets.token_urlsafe(16)
        org_scope = current_user.organization_id if current_user.role != UserRole.SUPER_ADMIN else None
        customer = User(
            email=clean_email,
            hashed_password=get_password_hash(raw_pw),
            full_name=data.full_name.strip(),
            phone=data.phone.strip() if data.phone else None,
            role=UserRole.CUSTOMER,
            organization_id=org_scope,
            is_active=data.is_active,
            email_verified=bool(data.password),
        )
        db.add(customer)
        db.flush()

        profile = CustomerProfile(
            user_id=customer.id,
            company_name=data.company_name.strip() if data.company_name else None,
            gst_number=data.gst_number.strip() if data.gst_number else None,
            default_pickup_address=data.default_pickup_address.strip() if data.default_pickup_address else None,
            default_delivery_address=data.default_delivery_address.strip() if data.default_delivery_address else None,
        )
        db.add(profile)
        record_audit_log(
            db,
            action="CUSTOMER_CREATED",
            resource_type="CUSTOMER",
            resource_id=str(customer.id),
            actor=current_user,
            organization_id=org_scope,
            details={"email": customer.email, "full_name": customer.full_name},
        )
        db.commit()
        db.refresh(customer)
        return customer

    @staticmethod
    def update_customer_admin(
        db: Session,
        current_user: User,
        customer_id: int,
        data: CustomerAdminUpdate,
    ) -> User:
        if current_user.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN, UserRole.BRANCH_MANAGER}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff privilege required")
        customer = CustomerService.get_customer(db, current_user, customer_id)
        CustomerService._ensure_customer_scope(db, current_user, customer)

        if data.full_name is not None:
            customer.full_name = data.full_name.strip()
        if data.phone is not None:
            customer.phone = data.phone.strip() or None
        if data.is_active is not None:
            customer.is_active = data.is_active
            if data.is_active is False:
                customer.tokens_valid_after = datetime.now(timezone.utc)

        profile = customer.customer_profile
        if not profile:
            profile = CustomerProfile(user_id=customer.id)
            db.add(profile)
            db.flush()
        if data.company_name is not None:
            profile.company_name = data.company_name.strip() or None
        if data.gst_number is not None:
            profile.gst_number = data.gst_number.strip() or None
        if data.default_pickup_address is not None:
            profile.default_pickup_address = data.default_pickup_address.strip() or None
        if data.default_delivery_address is not None:
            profile.default_delivery_address = data.default_delivery_address.strip() or None

        record_audit_log(
            db,
            action="CUSTOMER_UPDATED",
            resource_type="CUSTOMER",
            resource_id=str(customer.id),
            actor=current_user,
            organization_id=current_user.organization_id,
            details={"email": customer.email, "is_active": customer.is_active},
        )
        db.commit()
        db.refresh(customer)
        return customer

    @staticmethod
    def delete_or_anonymize_customer(
        db: Session,
        current_user: User,
        customer_id: int,
    ) -> Dict[str, Any]:
        if current_user.role not in {UserRole.SUPER_ADMIN, UserRole.ORG_ADMIN}:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin privileges required")
        customer = CustomerService.get_customer(db, current_user, customer_id)
        CustomerService._ensure_customer_scope(db, current_user, customer)

        parcel_count = db.query(Parcel.id).filter(Parcel.customer_id == customer.id).count()
        invoice_count = (
            db.query(Invoice.id).join(Parcel, Invoice.parcel_id == Parcel.id).filter(Parcel.customer_id == customer.id).count()
        )
        if parcel_count > 0 or invoice_count > 0:
            customer.full_name = f"Anonymized Customer #{customer.id}"
            customer.email = f"anonymized_{customer.id}@retained.local"
            customer.phone = None
            customer.is_active = False
            customer.tokens_valid_after = datetime.now(timezone.utc)
            if customer.customer_profile:
                customer.customer_profile.company_name = None
                customer.customer_profile.gst_number = None
                customer.customer_profile.default_pickup_address = None
                customer.customer_profile.default_delivery_address = None
            record_audit_log(
                db,
                action="CUSTOMER_ANONYMIZED",
                resource_type="CUSTOMER",
                resource_id=str(customer.id),
                actor=current_user,
                organization_id=current_user.organization_id,
                details={"parcel_count": parcel_count, "invoice_count": invoice_count},
            )
            db.commit()
            return {
                "id": customer.id,
                "deleted": False,
                "anonymized": True,
                "message": f"Preserved {parcel_count} historical shipment(s) and anonymized PII.",
            }

        db.query(AccountInvitation).filter(AccountInvitation.user_id == customer.id).delete()
        if customer.customer_profile:
            db.delete(customer.customer_profile)
        cid = customer.id
        cemail = customer.email
        db.delete(customer)
        record_audit_log(
            db,
            action="CUSTOMER_DELETED",
            resource_type="CUSTOMER",
            resource_id=str(cid),
            actor=current_user,
            organization_id=current_user.organization_id,
            details={"email": cemail},
        )
        db.commit()
        return {"id": cid, "deleted": True, "anonymized": False, "message": "Customer account deleted cleanly."}

    @staticmethod
    def list_customers(db: Session, current_user: User, search: Optional[str] = None) -> List[User]:
        query = db.query(User).filter(User.role == UserRole.CUSTOMER)

        if current_user.role != UserRole.SUPER_ADMIN and current_user.organization_id:
            org_branch_ids = [b.id for b in current_user.organization.branches] if current_user.organization else []
            if org_branch_ids:
                subquery = db.query(Parcel.customer_id).filter(
                    (Parcel.origin_branch_id.in_(org_branch_ids)) |
                    (Parcel.dest_branch_id.in_(org_branch_ids))
                ).distinct()
                query = query.filter(User.id.in_(subquery))
            else:
                return []

        if search:
            query = query.filter(
                (User.full_name.ilike(f"%{search}%")) |
                (User.email.ilike(f"%{search}%")) |
                (User.phone.ilike(f"%{search}%"))
            )
        return query.order_by(User.created_at.desc()).all()

    @staticmethod
    def get_customer(db: Session, current_user: User, customer_id: int) -> User:
        if current_user.role == UserRole.CUSTOMER and current_user.id != customer_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
        customer = db.query(User).filter(User.id == customer_id, User.role == UserRole.CUSTOMER).first()
        if not customer:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Customer not found")
        return customer

    @staticmethod
    def update_customer_profile(db: Session, current_user: User, data: CustomerProfileUpdateRequest) -> User:
        user = db.query(User).filter(User.id == current_user.id).first()
        if not user:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

        if data.full_name:
            user.full_name = data.full_name
        if data.phone is not None:
            user.phone = data.phone

        profile = user.customer_profile
        if not profile:
            profile = CustomerProfile(user_id=user.id)
            db.add(profile)
            db.flush()

        if data.company_name is not None:
            profile.company_name = data.company_name
        if data.gst_number is not None:
            profile.gst_number = data.gst_number
        if data.default_pickup_address is not None:
            profile.default_pickup_address = data.default_pickup_address
        if data.default_delivery_address is not None:
            profile.default_delivery_address = data.default_delivery_address

        db.commit()
        db.refresh(user)
        return user

    @staticmethod
    def get_customer_parcels(db: Session, current_user: User, customer_id: int) -> List[Parcel]:
        CustomerService.get_customer(db, current_user, customer_id)
        query = db.query(Parcel).filter(Parcel.customer_id == customer_id)
        if current_user.role != UserRole.SUPER_ADMIN and current_user.role != UserRole.CUSTOMER:
            if current_user.organization_id and current_user.organization:
                org_branch_ids = [b.id for b in current_user.organization.branches]
                query = query.filter(
                    (Parcel.origin_branch_id.in_(org_branch_ids)) |
                    (Parcel.dest_branch_id.in_(org_branch_ids))
                )
        return query.order_by(Parcel.created_at.desc()).all()
