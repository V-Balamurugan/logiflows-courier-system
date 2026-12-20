"""Phase 19 Authorized, Formula-Safe, Expiring CSV & PDF Analytics Export Service."""
from __future__ import annotations

import base64
import csv
from datetime import datetime, timedelta, timezone
import io
import json
import secrets
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, status
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from app.models.analytics_bi import AnalyticsExportJob
from app.models.enums import UserRole
from app.models.organization import Organization
from app.models.user import User
from app.services.analytics.bi_analytics_service import BIAnalyticsService
from app.services.analytics.kpi_registry import METRIC_VERSION
from app.services.audit_service import record_audit_log
from app.utils.xlsx_helper import write_xlsx_bytes

MAX_EXPORT_ROWS = 5000


def sanitize_csv_cell(val: Any) -> Any:
    """Neutralize spreadsheet formula injection characters (=, +, -, @, tab, CR)."""
    if isinstance(val, str) and val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{val}"
    return val


class ExportService:
    """Generates authorized, scoped CSV/PDF business intelligence exports with audit logging and expiration."""

    SUPPORTED_TYPES = {
        "OVERVIEW",
        "SHIPMENTS",
        "BRANCHES",
        "COMPANIES",
        "AGENTS",
        "DISPATCH",
        "FLEET_ROUTES",
        "FINANCE",
    }

    @classmethod
    def _build_rows_for_report(
        cls,
        db: Session,
        actor: User,
        report_type: str,
        filters: Dict[str, Any],
    ) -> Tuple[List[str], List[List[Any]], str]:
        rt = report_type.strip().upper()
        if rt not in cls.SUPPORTED_TYPES:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unsupported report_type '{report_type}'.",
            )

        classification = "INTERNAL_OPERATIONAL"
        if rt == "FINANCE":
            classification = "CONFIDENTIAL_FINANCIAL"
            data = BIAnalyticsService.get_financial_analytics(db, actor, **filters)
            headers = ["Metric", "Value", "Unit"]
            rows = [
                ["Recognized Shipping Revenue", data["recognized_shipping_revenue_inr"], "INR"],
                ["Invoiced Total", data["invoiced_total_inr"], "INR"],
                ["Pending Receivables", data["pending_receivables_inr"], "INR"],
                ["Completed Refunds", data["refunds_completed_inr"], "INR"],
                ["Cash Shipping Collections", data["cash_shipping_collections_inr"], "INR"],
                ["Merchant COD Liabilities (Account 2300)", data["merchant_cod_liabilities_inr"], "INR"],
                ["Unremitted COD Liability", data["merchant_cod_unremitted_inr"], "INR"],
                ["Recorded Operational Expenses", data["recorded_expenses_inr"], "INR"],
                ["Estimated Contribution Margin", data["unit_economics"]["estimated_contribution_margin_inr"], "INR"],
            ]
            return headers, rows, classification

        if rt == "SHIPMENTS":
            data = BIAnalyticsService.get_shipment_and_sla_analytics(db, actor, **filters)
            headers = ["Category", "Metric", "Value"]
            rows = [[ "Counts", k, v ] for k, v in data["counts"].items()]
            rows.extend([[ "SLA", k, v ] for k, v in data["sla"].items() if k != "denominator_note"])
            rows.extend([[ "Durations", k, json.dumps(v) ] for k, v in data["durations"].items()])
            return headers, rows, classification

        if rt == "BRANCHES":
            data = BIAnalyticsService.get_branch_analytics(db, actor, **filters)
            headers = [
                "Branch Code",
                "Branch Name",
                "Company",
                "Locality",
                "Incoming",
                "Outgoing",
                "Inventory",
                "Pending Sort",
                "Pending Last-Mile",
                "Avg Dwell (min)",
                "Delayed",
                "Overloaded",
            ]
            rows = [
                [
                    b["branch_code"],
                    b["branch_name"],
                    b["company_name"],
                    b["locality"],
                    b["incoming_parcels"],
                    b["outgoing_parcels"],
                    b["current_inventory"],
                    b["pending_sorting"],
                    b["pending_last_mile_assignment"],
                    b["avg_dwell_time_min"],
                    b["delayed_shipments"],
                    b["overloaded_advisory"],
                ]
                for b in data["branches"][:MAX_EXPORT_ROWS]
            ]
            return headers, rows, classification

        if rt == "COMPANIES":
            data = BIAnalyticsService.get_company_analytics(db, actor, **filters)
            classification = "CONFIDENTIAL_PARTNER"
            headers = [
                "Code",
                "Company",
                "Bookings",
                "Completed",
                "SLA On-Time %",
                "Exceptions",
                "Fleet Util %",
                "Revenue INR",
                "Refunds INR",
                "Expenses INR",
            ]
            rows = [
                [
                    c["company_code"],
                    c["company_name"],
                    c["booking_volume"],
                    c["completed_deliveries"],
                    c["on_time_delivery_rate_pct"],
                    c["delivery_exceptions"],
                    c["fleet_utilization_pct"],
                    c["recognized_revenue_inr"],
                    c["refunds_inr"],
                    c["operational_costs_inr"],
                ]
                for c in data["companies"][:MAX_EXPORT_ROWS]
            ]
            return headers, rows, classification

        if rt == "AGENTS":
            data = BIAnalyticsService.get_agent_analytics(db, actor, **filters)
            headers = [
                "Employee Code",
                "Name",
                "Company",
                "Branch",
                "Completed",
                "Active",
                "Pickup Rate %",
                "Delivery Rate %",
                "Avg Duration (min)",
                "Planned Distance (km)",
            ]
            rows = [
                [
                    a["employee_code"],
                    a["employee_name"],
                    a["company_name"],
                    a["branch_name"],
                    a["completed_assignments"],
                    a["active_assignments"],
                    a["pickup_completion_rate_pct"],
                    a["delivery_completion_rate_pct"],
                    a["avg_assignment_duration_min"],
                    a["planned_route_distance_km"],
                ]
                for a in data["agents"][:MAX_EXPORT_ROWS]
            ]
            return headers, rows, classification

        if rt == "DISPATCH":
            data = BIAnalyticsService.get_dispatch_analytics(db, actor, **filters)
            headers = ["Metric", "Value"]
            rows = [
                ["Dispatch Requests", data["dispatch_requests"]],
                ["Successful Auto Assignments", data["successful_auto_assignments"]],
                ["Manual Fallback Assignments", data["manual_fallback_assignments"]],
                ["15-Min Escalations", data["fifteen_min_escalations"]],
                ["Radius Expansions", data["radius_expansion_count"]],
                ["Offers Issued", data["offers"]["issued"]],
                ["Offers Accepted", data["offers"]["accepted"]],
                ["Offers Declined", data["offers"]["declined"]],
                ["Offers Expired", data["offers"]["expired"]],
                ["Concurrent Conflicts", data["offers"]["concurrent_conflicts"]],
                ["Jain Fairness Index", data["fairness"]["jains_fairness_index"]],
            ]
            return headers, rows, classification

        if rt == "FLEET_ROUTES":
            data = BIAnalyticsService.get_fleet_and_route_analytics(db, actor, **filters)
            headers = ["Vehicle Reg", "Type", "Status", "Completed Trips", "Recorded km", "Planned km", "Weight Util %"]
            rows = [
                [
                    v["registration_number"],
                    v["vehicle_type"],
                    v["status"],
                    v["completed_trips"],
                    v["total_recorded_distance_km"],
                    v["planned_route_distance_km"],
                    v["weight_utilization_pct"],
                ]
                for v in data["fleet"]["vehicles"][:MAX_EXPORT_ROWS]
            ]
            return headers, rows, classification

        # OVERVIEW default
        data = BIAnalyticsService.get_overview(db, actor, **filters)
        headers = ["Section", "Metric", "Value"]
        rows = [["Primary", k, v] for k, v in data["primary_kpis"].items()]
        rows.extend([["Summary", k, v] for k, v in data["operational_summary"].items()])
        return headers, rows, classification

    @classmethod
    def create_export_job(
        cls,
        db: Session,
        actor: User,
        *,
        report_type: str,
        export_format: str = "CSV",
        filters: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        if actor.role == UserRole.CUSTOMER:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Bulk report exports are restricted to authorized operations personnel.",
            )
        clean_filters = filters or {}
        scope = BIAnalyticsService.resolve_scope(db, actor, **clean_filters)
        fmt = export_format.strip().upper()
        fmt = (export_format or "CSV").strip().upper()
        if fmt == "XLSX":
            fmt = "EXCEL"
        if fmt not in {"CSV", "PDF", "EXCEL"}:
            raise HTTPException(status_code=422, detail="Export format must be CSV, EXCEL, or PDF.")

        headers, rows, classification = cls._build_rows_for_report(db, actor, report_type, clean_filters)
        org_label = "Platform Global (LogiFlows)"
        if scope["organization_id"] is not None:
            org = db.query(Organization).filter(Organization.id == scope["organization_id"]).first()
            org_label = org.name if org else f"Org #{scope['organization_id']}"

        dist_label = ", ".join(scope["active_districts"]) or "VIRUDHUNAGAR"
        win_label = (
            f"{scope['window']['start_date_ist']} to {scope['window']['end_date_ist']} IST"
            if scope["window"]["start_date_ist"]
            else f"Preset: {scope['window']['preset']}"
        )
        now = datetime.now(timezone.utc)
        export_id = f"EXP-{now.strftime('%Y%m%d')}-{secrets.token_hex(8).upper()}"

        if fmt == "CSV":
            buf = io.StringIO()
            writer = csv.writer(buf)
            writer.writerow(["# LogiFlows Global Limited Operational Report", f"Report: {report_type.upper()}"])
            writer.writerow(["# Organization", sanitize_csv_cell(org_label), "District", sanitize_csv_cell(dist_label)])
            writer.writerow(["# Window", sanitize_csv_cell(win_label), "Classification", classification])
            writer.writerow(["# Generated UTC", now.isoformat(), "Metric Version", METRIC_VERSION])
            writer.writerow(headers)
            for row in rows:
                writer.writerow([sanitize_csv_cell("" if cell is None else cell) for cell in row])
            payload_text = buf.getvalue()
            payload_b64 = None
            content_type = "text/csv; charset=utf-8"
            file_name = f"logiflows_{report_type.lower()}_{now.strftime('%Y%m%d_%H%M')}.csv"
        elif fmt == "EXCEL":
            safe_rows = [[sanitize_csv_cell("" if cell is None else cell) for cell in row] for row in rows]
            xlsx_bytes = write_xlsx_bytes(headers, safe_rows, sheet_name=report_type.upper()[:31])
            payload_text = None
            payload_b64 = base64.b64encode(xlsx_bytes).decode("ascii")
            content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            file_name = f"logiflows_{report_type.lower()}_{now.strftime('%Y%m%d_%H%M')}.xlsx"
        else:
            pdf_buf = io.BytesIO()
            doc = SimpleDocTemplate(pdf_buf, pagesize=A4, title=f"LogiFlows {report_type} Report")
            styles = getSampleStyleSheet()
            story: List[Any] = [
                Paragraph(f"LogiFlows Global Limited — {report_type.upper()} Analytics Report", styles["Title"]),
                Spacer(1, 8),
                Paragraph(
                    f"<b>Organization:</b> {org_label} &nbsp;|&nbsp; <b>District Scope:</b> {dist_label}<br/>"
                    f"<b>Reporting Period:</b> {win_label} &nbsp;|&nbsp; <b>Classification:</b> {classification}<br/>"
                    f"<b>Generated (UTC):</b> {now.isoformat()} &nbsp;|&nbsp; <b>Metric Version:</b> {METRIC_VERSION}",
                    styles["Normal"],
                ),
                Spacer(1, 12),
            ]
            tbl_data = [headers] + [[("" if c is None else str(c))[:48] for c in r] for r in rows[:200]]
            tbl = Table(tbl_data, repeatRows=1)
            tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#030407")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#D4FF24")),
                        ("FONTSIZE", (0, 0), (-1, -1), 8),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ]
                )
            )
            story.append(tbl)
            doc.build(story)
            payload_text = None
            payload_b64 = base64.b64encode(pdf_buf.getvalue()).decode("ascii")
            content_type = "application/pdf"
            file_name = f"logiflows_{report_type.lower()}_{now.strftime('%Y%m%d_%H%M')}.pdf"

        job = AnalyticsExportJob(
            export_id=export_id,
            organization_id=scope["organization_id"],
            branch_id=scope["branch_id"],
            requested_by_id=actor.id,
            report_type=report_type.upper(),
            export_format=fmt,
            filters_json=json.dumps(clean_filters, default=str),
            status="COMPLETED",
            row_count=len(rows),
            data_classification=classification,
            file_name=file_name,
            content_type=content_type,
            payload_text=payload_text,
            payload_base64=payload_b64,
            download_count=0,
            expires_at=now + timedelta(hours=24),
        )
        db.add(job)
        db.flush()

        record_audit_log(
            db,
            action="ANALYTICS_EXPORT_GENERATED",
            resource_type="AnalyticsExportJob",
            resource_id=job.export_id,
            actor=actor,
            details={"report_type": job.report_type, "format": fmt, "row_count": len(rows), "classification": classification},
        )
        db.commit()
        db.refresh(job)
        return cls._serialize_job(job)

    @staticmethod
    def _serialize_job(job: AnalyticsExportJob) -> Dict[str, Any]:
        return {
            "export_id": job.export_id,
            "report_type": job.report_type,
            "export_format": job.export_format,
            "status": job.status,
            "row_count": job.row_count,
            "data_classification": job.data_classification,
            "file_name": job.file_name,
            "content_type": job.content_type,
            "download_count": job.download_count,
            "expires_at": job.expires_at.isoformat() if job.expires_at else None,
            "created_at": job.created_at.isoformat() if job.created_at else None,
        }

    @classmethod
    def list_exports(cls, db: Session, actor: User) -> List[Dict[str, Any]]:
        if actor.role == UserRole.CUSTOMER:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Staff authorization required.")
        q = db.query(AnalyticsExportJob)
        if actor.role != UserRole.SUPER_ADMIN:
            q = q.filter(AnalyticsExportJob.organization_id == actor.organization_id)
        if actor.role in {UserRole.BRANCH_MANAGER, UserRole.DELIVERY_AGENT}:
            q = q.filter(AnalyticsExportJob.requested_by_id == actor.id)
        return [cls._serialize_job(j) for j in q.order_by(AnalyticsExportJob.created_at.desc()).limit(50).all()]

    @staticmethod
    def download_export(db: Session, actor: User, export_id: str) -> Tuple[bytes, str, str]:
        job = db.query(AnalyticsExportJob).filter(AnalyticsExportJob.export_id == export_id).first()
        if not job:
            raise HTTPException(status_code=404, detail="Export job not found.")
        if actor.role != UserRole.SUPER_ADMIN and job.organization_id != actor.organization_id:
            raise HTTPException(status_code=403, detail="Cross-organization export access denied.")
        if actor.role in {UserRole.DELIVERY_AGENT, UserRole.CUSTOMER} and job.requested_by_id != actor.id:
            raise HTTPException(status_code=403, detail="Unauthorized export access.")

        now = datetime.now(timezone.utc)
        exp = job.expires_at if job.expires_at.tzinfo else job.expires_at.replace(tzinfo=timezone.utc)
        if now > exp:
            raise HTTPException(status_code=410, detail="Export download link has expired. Regenerate the report.")

        job.download_count += 1
        record_audit_log(
            db,
            action="ANALYTICS_EXPORT_DOWNLOADED",
            resource_type="AnalyticsExportJob",
            resource_id=job.export_id,
            actor=actor,
            details={"download_count": job.download_count},
        )
        db.commit()

        raw = (
            job.payload_text.encode("utf-8")
            if job.payload_text is not None
            else base64.b64decode(job.payload_base64 or "")
        )
        return raw, job.content_type, job.file_name
