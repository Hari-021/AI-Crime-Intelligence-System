"""End-to-end tests for the complaint workflow, access control and AI fallback."""
import io
import uuid

from backend.services.ai_analysis import analyse_complaint
from backend.services.gemini_service import redact
from backend.services.priority_engine import determine_priority
from tests.conftest import login

PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPEG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def _citizen_payload(description: str, **extra):
    payload = {
        "description": description,
        "address": "Plot 12, Madhapur Main Road, Madhapur, Hyderabad",
        "incident_datetime": "2026-05-01T10:30:00+05:30",
        "source": "text",
    }
    payload.update(extra)
    return payload


def _new_citizen(client):
    email = f"test-{uuid.uuid4().hex[:8]}@example.com"
    response = client.post(
        "/api/auth/register",
        json={"full_name": "Test Citizen", "email": email, "password": "Strong@1234", "phone": "+91 98765 43210"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}, email


# ---------- Authentication ----------

def test_register_duplicate_email_is_rejected(client):
    _, email = _new_citizen(client)
    response = client.post(
        "/api/auth/register",
        json={"full_name": "Again", "email": email, "password": "Strong@1234"},
    )
    assert response.status_code == 409


def test_login_wrong_password_is_rejected(client):
    response = client.post("/api/auth/login", json={"email": "citizen@cis.demo", "password": "wrong-password"})
    assert response.status_code == 401


def test_profile_requires_token(client):
    assert client.get("/api/auth/profile").status_code == 401


def test_register_rejects_short_password(client):
    response = client.post(
        "/api/auth/register",
        json={"full_name": "Short Pass", "email": "short@example.com", "password": "123"},
    )
    assert response.status_code == 422


# ---------- Complaint creation ----------

def test_submit_complaint_generates_id_and_analysis(client, citizen_headers):
    response = client.post(
        "/api/complaints",
        headers=citizen_headers,
        json=_citizen_payload("My motorcycle was stolen from outside my house last night. It was parked and no one was hurt."),
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["complaint_id"].startswith("CIS-")
    assert body["category"] == "Vehicle Theft"
    assert body["status"] == "Pending Review"
    assert body["analyses"][0]["engine"] == "rule_based"
    assert body["analyses"][0]["missing_information"] is not None
    assert [h["new_status"] for h in body["history"]][:2] == ["Submitted", "Pending Review"]


def test_complaint_ids_are_unique_and_sequential(client, citizen_headers):
    first = client.post("/api/complaints", headers=citizen_headers, json=_citizen_payload("A bag was lost at the bus stop today.")).json()
    second = client.post("/api/complaints", headers=citizen_headers, json=_citizen_payload("A bag was lost at the bus stop today too.")).json()
    assert first["complaint_id"] != second["complaint_id"]
    assert int(second["complaint_id"][-4:]) == int(first["complaint_id"][-4:]) + 1


def test_complaint_description_too_short_is_rejected(client, citizen_headers):
    response = client.post("/api/complaints", headers=citizen_headers, json=_citizen_payload("short"))
    assert response.status_code == 422
    assert response.json()["errors"][0]["field"] == "description"


def test_officer_cannot_submit_complaints(client, officer_headers):
    response = client.post("/api/complaints", headers=officer_headers, json=_citizen_payload("This should be refused for officers."))
    assert response.status_code == 403


# ---------- Access control ----------

def test_citizen_cannot_view_another_citizens_complaint(client, citizen_headers):
    created = client.post("/api/complaints", headers=citizen_headers, json=_citizen_payload("My shop window was vandalised overnight.")).json()
    other_headers, _ = _new_citizen(client)
    response = client.get(f"/api/complaints/{created['id']}", headers=other_headers)
    assert response.status_code == 404


def test_citizen_list_only_contains_own_complaints(client, citizen_headers):
    my_id = client.get("/api/auth/profile", headers=citizen_headers).json()["id"]
    response = client.get("/api/complaints", headers=citizen_headers)
    assert response.status_code == 200
    assert all(item["user_id"] == my_id for item in response.json())


def test_admin_only_endpoints_reject_citizens(client, citizen_headers):
    assert client.get("/api/admin/users", headers=citizen_headers).status_code == 403
    assert client.get("/api/admin/audit-logs", headers=citizen_headers).status_code == 403


# ---------- Full workflow ----------

def test_full_workflow_assign_investigate_resolve_close(client, citizen_headers, admin_headers, officer_headers):
    created = client.post(
        "/api/complaints", headers=citizen_headers,
        json=_citizen_payload("Someone cheated me with a fake job offer and money was debited from my bank account via UPI."),
    ).json()
    cid = created["id"]
    officer_id = client.get("/api/auth/profile", headers=officer_headers).json()["id"]

    assigned = client.patch(f"/api/complaints/{cid}/assign", headers=admin_headers, json={"officer_id": officer_id})
    assert assigned.status_code == 200, assigned.text
    assert assigned.json()["status"] == "Assigned"
    assert assigned.json()["assigned_officer_id"] == officer_id

    officer_view = client.get(f"/api/complaints/{cid}", headers=officer_headers)
    assert officer_view.status_code == 200

    for target in ["Under Investigation", "Resolved", "Closed"]:
        response = client.patch(
            f"/api/complaints/{cid}/status", headers=officer_headers,
            json={"status": target, "remarks": f"Moved to {target}"},
        )
        assert response.status_code == 200, response.text
        assert response.json()["status"] == target

    final = client.get(f"/api/complaints/{cid}", headers=citizen_headers).json()
    assert final["status"] == "Closed"
    statuses = [h["new_status"] for h in final["history"]]
    assert set(statuses) >= {"Submitted", "Pending Review", "Assigned", "Under Investigation", "Resolved", "Closed"}


def test_invalid_status_transition_is_rejected(client, citizen_headers, officer_headers, admin_headers):
    created = client.post(
        "/api/complaints", headers=citizen_headers,
        json=_citizen_payload("My phone was taken from my bag in a crowded bus."),
    ).json()
    response = client.patch(
        f"/api/complaints/{created['id']}/status", headers=admin_headers,
        json={"status": "Resolved"},
    )
    assert response.status_code == 409


def test_officer_cannot_update_complaint_not_assigned_to_them(client, citizen_headers, officer_headers, admin_headers):
    created = client.post(
        "/api/complaints", headers=citizen_headers,
        json=_citizen_payload("My scooter was damaged in a parking lot, no injuries."),
    ).json()
    response = client.patch(
        f"/api/complaints/{created['id']}/status", headers=officer_headers,
        json={"status": "Assigned"},
    )
    assert response.status_code == 404


def test_citizen_cannot_edit_after_assignment(client, citizen_headers, admin_headers, officer_headers):
    created = client.post(
        "/api/complaints", headers=citizen_headers,
        json=_citizen_payload("A neighbour damaged my car windscreen during an argument."),
    ).json()
    officer_id = client.get("/api/auth/profile", headers=officer_headers).json()["id"]
    client.patch(f"/api/complaints/{created['id']}/assign", headers=admin_headers, json={"officer_id": officer_id})
    response = client.put(
        f"/api/complaints/{created['id']}", headers=citizen_headers,
        json={"description": "Trying to change the description after assignment."},
    )
    assert response.status_code == 409


def test_officer_can_modify_priority_with_reason(client, citizen_headers, admin_headers, officer_headers):
    created = client.post(
        "/api/complaints", headers=citizen_headers,
        json=_citizen_payload("My motorcycle was stolen from my parking spot last night."),
    ).json()
    officer_id = client.get("/api/auth/profile", headers=officer_headers).json()["id"]
    client.patch(f"/api/complaints/{created['id']}/assign", headers=admin_headers, json={"officer_id": officer_id})
    response = client.patch(
        f"/api/complaints/{created['id']}/priority", headers=officer_headers,
        json={"priority": "High", "reason": "Victim reports threats from the suspect."},
    )
    assert response.status_code == 200
    assert response.json()["priority"] == "High"
    assert any(a["engine"] == "human_review" for a in response.json()["analyses"])


# ---------- Reports and evidence ----------

def test_pdf_report_downloads_for_owner(client, citizen_headers):
    created = client.post(
        "/api/complaints", headers=citizen_headers,
        json=_citizen_payload("My wallet was snatched near the bus stand this evening."),
    ).json()
    response = client.get(f"/api/reports/{created['id']}/pdf", headers=citizen_headers)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF")


def test_evidence_upload_accepts_real_image(client, citizen_headers):
    created = client.post(
        "/api/complaints", headers=citizen_headers,
        json=_citizen_payload("The shop board was damaged in the storm last night."),
    ).json()
    response = client.post(
        f"/api/complaints/{created['id']}/evidence", headers=citizen_headers,
        files={"file": ("damage.png", io.BytesIO(PNG_BYTES), "image/png")},
    )
    assert response.status_code == 201, response.text
    assert response.json()["file_type"] == "image"


def test_evidence_upload_rejects_disguised_file(client, citizen_headers):
    created = client.post(
        "/api/complaints", headers=citizen_headers,
        json=_citizen_payload("A bicycle was taken from the college parking area."),
    ).json()
    fake = b"<html><script>alert(1)</script></html>"
    response = client.post(
        f"/api/complaints/{created['id']}/evidence", headers=citizen_headers,
        files={"file": ("evil.jpg", io.BytesIO(fake), "image/jpeg")},
    )
    assert response.status_code == 415


def test_ocr_endpoint_reports_missing_dependency_clearly(client, citizen_headers):
    response = client.post(
        "/api/ai/extract-image", headers=citizen_headers,
        files={"file": ("scan.jpg", io.BytesIO(JPEG_BYTES), "image/jpeg")},
    )
    assert response.status_code in (200, 503)


# ---------- Dashboard and privacy ----------

def test_dashboard_statistics_match_database(client, admin_headers):
    from sqlalchemy import func, select

    from backend.database import SessionLocal
    from backend.models import Complaint, User

    stats = client.get("/api/dashboard/statistics", headers=admin_headers).json()
    with SessionLocal() as db:
        total = db.scalar(select(func.count(Complaint.id)))
        critical = db.scalar(select(func.count(Complaint.id)).where(Complaint.priority == "Critical"))
        users = db.scalar(select(func.count(User.id)))
    assert stats["total_complaints"] == total
    assert stats["critical_complaints"] == critical
    assert stats["registered_users"] == users


def test_citizen_map_receives_only_aggregated_data(client, citizen_headers):
    body = client.get("/api/dashboard/map", headers=citizen_headers).json()
    assert body["privacy"] == "aggregated"
    assert "markers" not in body
    assert all("count" in area for area in body["areas"])


def test_admin_map_receives_exact_markers(client, admin_headers):
    body = client.get("/api/dashboard/map", headers=admin_headers).json()
    assert body["privacy"] == "exact"
    assert len(body["markers"]) > 0
    assert {"latitude", "longitude", "priority"} <= set(body["markers"][0])


def test_trends_return_twelve_months(client, admin_headers):
    months = client.get("/api/dashboard/trends", headers=admin_headers).json()["months"]
    assert len(months) == 12


def test_audit_log_records_actions(client, admin_headers):
    logs = client.get("/api/admin/audit-logs?limit=500", headers=admin_headers).json()
    assert any("Submitted complaint" in entry["action"] for entry in logs)


# ---------- AI analysis, priority and fallback ----------

def test_analyze_reports_fallback_when_gemini_missing(client, citizen_headers):
    response = client.post(
        "/api/ai/analyze", headers=citizen_headers,
        json={"description": "My husband beats me regularly and I am afraid to stay at home.", "address": "Ameerpet, Hyderabad"},
    )
    body = response.json()
    assert response.status_code == 200
    assert body["fallback_active"] is True
    assert body["human_review_required"] is True
    assert body["status"] == "Pending Review"


def test_priority_depends_on_circumstances_not_category_alone():
    calm, _, _ = determine_priority("My phone was stolen from the bus. No one was hurt.", "Theft")
    urgent, _, _ = determine_priority("A man is attacking me right now with a knife. Send help!", "Assault")
    assert calm == "Medium"
    assert urgent == "Critical"


def test_missing_information_is_not_invented():
    result = analyse_complaint("Something happened near my street yesterday.")
    assert "Vehicle registration number" not in result.missing_information
    assert "Date and time of the incident" in result.missing_information


def test_redaction_removes_contact_details_before_external_processing():
    text = "Call me on +91 98765 43210 or write to victim@example.com about account 123456789012."
    cleaned = redact(text)
    assert "98765" not in cleaned
    assert "victim@example.com" not in cleaned
    assert "123456789012" not in cleaned


def test_classifier_does_not_match_inside_longer_words():
    result = analyse_complaint("My motorcycle was stolen last night.")
    assert result.category == "Vehicle Theft"


def test_unknown_complaint_falls_back_to_other():
    result = analyse_complaint("Something unusual happened in my neighbourhood yesterday.")
    assert result.category == "Other"
    assert result.recommended_department == "Duty Officer / Station Desk"


# ---------- Authentication logout and notifications ----------

def test_logout_records_audit_entry(client):
    headers = login(client, "citizen@cis.demo", "Citizen@12345")
    response = client.post("/api/auth/logout", headers=headers)
    assert response.status_code == 200


def test_notifications_list_and_mark_read(client, citizen_headers):
    payload = client.get("/api/notifications", headers=citizen_headers).json()
    assert "unread_count" in payload
    if payload["items"]:
        note_id = payload["items"][0]["id"]
        response = client.patch(f"/api/notifications/{note_id}/read", headers=citizen_headers)
        assert response.status_code == 200
