"""Fictional demo data: three accounts and 50 complaints across Hyderabad areas.

All names, phone numbers and incidents are invented for demonstration only.
Coordinates are approximate area centres so the map works offline.
"""
import json
import random
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backend.models import AIAnalysis, AuditLog, Complaint, Evidence, Notification, StatusHistory, User
from backend.security import hash_password
from backend.services.analysis_pipeline import run_analysis

DEMO_ACCOUNTS = [
    {"full_name": "Demo Administrator", "email": "admin@cis.demo", "password": "Admin@12345", "role": "admin", "phone": "+91 90000 00001"},
    {"full_name": "Inspector Demo Officer", "email": "officer@cis.demo", "password": "Officer@12345", "role": "officer", "phone": "+91 90000 00002"},
    {"full_name": "Demo Citizen", "email": "citizen@cis.demo", "password": "Citizen@12345", "role": "citizen", "phone": "+91 90000 00003"},
]

AREAS = {
    "Kukatpally": (17.4948, 78.3996),
    "Madhapur": (17.4483, 78.3915),
    "Gachibowli": (17.4401, 78.3489),
    "Ameerpet": (17.4375, 78.4483),
    "Secunderabad": (17.4399, 78.4983),
    "Miyapur": (17.4969, 78.3560),
    "Kondapur": (17.4619, 78.3647),
    "Begumpet": (17.4437, 78.4669),
    "Uppal": (17.4054, 78.5591),
    "Kompally": (17.5345, 78.4869),
}

# (description, extra info or None) per category. The real engine assigns category and priority.
TEMPLATES = [
    ("My motorcycle was stolen from outside my house last night. It was parked and no one was hurt.", "Black Honda Activa, no registration copy with me."),
    ("A man is attacking me right now with a knife outside my shop, please send help.", None),
    ("My neighbour stabbed my brother and he is bleeding heavily. It happened this morning.", None),
    ("Someone cheated me with a fake job offer and money was debited from my bank account via UPI.", "Transaction reference available on my phone."),
    ("My 8 year old son went missing from school today and has not come back home.", "Wearing a blue school uniform."),
    ("I received threatening messages and someone has been following me for two weeks.", None),
    ("My phone was taken from my bag in a crowded bus. No one was hurt.", None),
    ("Our house was broken into and jewellery worth about Rs 2 lakh was stolen while we were away.", None),
    ("A chain snatcher took my gold chain while I was walking. I received a minor scratch.", "There is CCTV near the junction."),
    ("My Instagram account was hacked and someone is asking my friends for money.", None),
    ("My husband beats me regularly and the in-laws support him. I am afraid to stay at home.", None),
    ("A car hit my scooter and fled from the spot. I have minor injuries.", "Witness saw the number plate partially."),
    ("My shop was vandalised last night and the glass windows were smashed.", "Photos of the damage are available."),
    ("I got a call asking for my OTP and then Rs 40,000 was withdrawn from my account.", "Bank has been informed."),
    ("A group of men held me at knifepoint and took my wallet and phone.", None),
    ("My lost bag contains my original documents. I lost it at the bus stop this afternoon.", None),
    ("I want to know the process to get a police clearance for a job application.", None),
    ("Someone broke into my parked car and stole the stereo system.", None),
    ("My daughter has not come back from college since yesterday evening. Her age is 19.", None),
    ("A rash driver hit a pedestrian near the signal and drove away. The victim is in hospital.", "Hospital name is known."),
]


def _incident_time(rng: random.Random, now: datetime) -> datetime:
    return now - timedelta(days=rng.randint(0, 340), hours=rng.randint(0, 23), minutes=rng.randint(0, 59))


def _status_plan(rng: random.Random) -> str:
    return rng.choices(
        ["Pending Review", "Assigned", "Under Investigation", "Resolved", "Closed"],
        weights=[30, 20, 25, 15, 10],
    )[0]


def seed_if_empty(db: Session) -> None:
    """Populate demo data only when the database has no users yet."""
    if db.scalar(select(func.count(User.id))):
        return
    seed_database(db)


def seed_database(db: Session, complaint_count: int = 50) -> None:
    rng = random.Random(2026)
    now = datetime.now(timezone.utc)

    users: dict[str, User] = {}
    for account in DEMO_ACCOUNTS:
        user = User(
            full_name=account["full_name"],
            email=account["email"],
            phone=account["phone"],
            password_hash=hash_password(account["password"]),
            role=account["role"],
            created_at=now - timedelta(days=rng.randint(30, 300)),
        )
        db.add(user)
        users[account["role"]] = user
    db.flush()

    extra_citizens = []
    for i in range(1, 6):
        citizen = User(
            full_name=f"Demo Resident {i}",
            email=f"resident{i}@cis.demo",
            phone=f"+91 90000 1{i:04d}",
            password_hash=hash_password("Resident@12345"),
            role="citizen",
            created_at=now - timedelta(days=rng.randint(10, 200)),
        )
        db.add(citizen)
        extra_citizens.append(citizen)
    db.flush()
    citizens = [users["citizen"]] + extra_citizens
    officer = users["officer"]

    # Second officer so assignment can be demonstrated
    second_officer = User(
        full_name="Sub-Inspector Demo Two",
        email="officer2@cis.demo",
        phone="+91 90000 00004",
        password_hash=hash_password("Officer@12345"),
        role="officer",
        created_at=now - timedelta(days=120),
    )
    db.add(second_officer)
    db.flush()
    officers = [officer, second_officer]

    year = now.year
    for index in range(1, complaint_count + 1):
        area = rng.choice(list(AREAS))
        base_lat, base_lon = AREAS[area]
        latitude = round(base_lat + rng.uniform(-0.004, 0.004), 6)
        longitude = round(base_lon + rng.uniform(-0.004, 0.004), 6)
        description, extra = TEMPLATES[(index - 1) % len(TEMPLATES)]
        incident_at = _incident_time(rng, now)
        address = f"{rng.randint(1, 240)}-{rng.randint(1, 9)}, Near {area} Main Road, {area}, Hyderabad"

        analysis = run_analysis(description, address, incident_at, extra)
        status = _status_plan(rng)
        citizen = rng.choice(citizens)
        created = min(incident_at + timedelta(hours=rng.randint(1, 48)), now)

        complaint = Complaint(
            complaint_id=f"CIS-{year}-{index:04d}",
            user_id=citizen.id,
            contact_name=citizen.full_name,
            contact_phone=citizen.phone,
            description=description if not extra else f"{description} {extra}",
            category=analysis["category"],
            priority=analysis["priority"],
            address=address,
            latitude=latitude,
            longitude=longitude,
            incident_datetime=incident_at,
            status=status,
            assigned_officer_id=None if status == "Pending Review" else rng.choice(officers).id,
            created_at=created,
            updated_at=created,
        )
        db.add(complaint)
        db.flush()

        db.add(Evidence(complaint_id=complaint.id, file_type="text", extracted_text=description))
        db.add(AIAnalysis(
            complaint_id=complaint.id,
            summary=analysis["incident_summary"],
            category=analysis["category"],
            priority=analysis["priority"],
            priority_reason=analysis["priority_reason"],
            keywords=json.dumps(analysis["extracted_keywords"]),
            recommended_department=analysis["recommended_department"],
            missing_information=json.dumps(analysis["missing_information"]),
            engine=analysis["engine"],
            created_at=created,
        ))

        trail = ["Submitted", "Pending Review"]
        order = ["Assigned", "Under Investigation", "Resolved", "Closed"]
        if status != "Pending Review":
            trail += order[: order.index(status) + 1]
        previous = None
        for step in trail:
            db.add(StatusHistory(
                complaint_id=complaint.id,
                previous_status=previous,
                new_status=step,
                updated_by=citizen.id if step == "Submitted" else officer.id,
                remarks="Demo record",
                updated_at=created + timedelta(hours=trail.index(step)),
            ))
            previous = step

        db.add(AuditLog(user_id=citizen.id, action=f"Submitted complaint {complaint.complaint_id}", timestamp=created))
        db.add(Notification(user_id=citizen.id, message=f"Your complaint {complaint.complaint_id} has been received.", created_at=created))

    db.commit()
