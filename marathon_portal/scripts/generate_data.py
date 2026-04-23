"""
generate_data.py
----------------
Generates synthetic marathon registration dataset (1000+ rows).
Introduces intentional dirty data to simulate real-world scenarios.
"""

import csv
import random
import uuid
from datetime import datetime, timedelta
from faker import Faker

fake = Faker("en_IN")
random.seed(42)

EVENTS = [
    {"event_id": "EVT001", "name": "Mumbai Marathon 2024",    "city": "Mumbai",    "date": "2024-01-21", "distance_km": 42.2},
    {"event_id": "EVT002", "name": "Delhi Half Marathon 2024", "city": "Delhi",     "date": "2024-02-18", "distance_km": 21.1},
    {"event_id": "EVT003", "name": "Bengaluru Ultra 2024",    "city": "Bengaluru", "date": "2024-03-10", "distance_km": 50.0},
    {"event_id": "EVT004", "name": "Kolkata Run Fest 2024",   "city": "Kolkata",   "date": "2024-04-07", "distance_km": 10.0},
    {"event_id": "EVT005", "name": "Chennai Marathon 2024",   "city": "Chennai",   "date": "2024-05-12", "distance_km": 42.2},
]

CATEGORIES = ["Open", "Elite", "Veteran (40+)", "Junior (U18)"]
GENDERS     = ["Male", "Female", "Non-Binary"]
BLOOD_GROUPS= ["A+", "A-", "B+", "B-", "O+", "O-", "AB+", "AB-"]
CITIES      = ["Mumbai", "Delhi", "Bengaluru", "Kolkata", "Chennai",
               "Hyderabad", "Pune", "Ahmedabad", "Jaipur", "Lucknow",
               "mumbai", "DELHI", "bangalore", "kolkata", " Chennai "]  # dirty city names

def random_date(start_year=1975, end_year=2006):
    start = datetime(start_year, 1, 1)
    end   = datetime(end_year, 12, 31)
    return (start + timedelta(days=random.randint(0, (end - start).days))).strftime("%Y-%m-%d")

def maybe_dirty(value, blank_prob=0.03, none_prob=0.02):
    """Randomly introduce missing or null values."""
    r = random.random()
    if r < blank_prob:
        return ""
    if r < blank_prob + none_prob:
        return None
    return value

def generate_participants(n=1050):
    participants = []
    used_emails  = set()
    used_ids     = set()

    for _ in range(n):
        pid = f"P{str(uuid.uuid4().int)[:8]}"
        while pid in used_ids:
            pid = f"P{str(uuid.uuid4().int)[:8]}"
        used_ids.add(pid)

        first = fake.first_name()
        last  = fake.last_name()

        # Intentional dirty: some names in ALL CAPS or extra spaces
        if random.random() < 0.07:
            first = first.upper()
        if random.random() < 0.05:
            last  = "  " + last

        email = maybe_dirty(fake.email())
        if email and email in used_emails:
            email = f"{pid.lower()}@example.com"
        if email:
            used_emails.add(email)

        city = random.choice(CITIES)

        # Intentional dirty: age outliers
        age = random.randint(16, 70)
        if random.random() < 0.03:
            age = random.choice([-1, 0, 150, 200])

        participants.append({
            "participant_id": pid,
            "first_name":     first,
            "last_name":      maybe_dirty(last, blank_prob=0.02),
            "email":          email,
            "phone":          maybe_dirty(fake.phone_number()),
            "dob":            random_date(),
            "age":            age,
            "gender":         random.choice(GENDERS),
            "city":           city,
            "blood_group":    maybe_dirty(random.choice(BLOOD_GROUPS), blank_prob=0.1),
            "t_shirt_size":   random.choice(["XS","S","M","L","XL","XXL"]),
            "emergency_contact": maybe_dirty(fake.name(), blank_prob=0.08),
            "emergency_phone":   maybe_dirty(fake.phone_number(), blank_prob=0.08),
            "registered_at":     (datetime(2024,1,1) + timedelta(days=random.randint(0,180))).strftime("%Y-%m-%d %H:%M:%S"),
        })
    return participants

def generate_registrations(participants):
    registrations = []
    used_reg_ids  = set()

    for p in participants:
        event    = random.choice(EVENTS)
        reg_id   = f"REG{str(uuid.uuid4().int)[:10]}"
        while reg_id in used_reg_ids:
            reg_id = f"REG{str(uuid.uuid4().int)[:10]}"
        used_reg_ids.add(reg_id)

        bib = random.randint(1000, 9999)
        registrations.append({
            "registration_id":  reg_id,
            "participant_id":   p["participant_id"],
            "event_id":         event["event_id"],
            "category":         random.choice(CATEGORIES),
            "bib_number":       bib,
            "payment_status":   random.choice(["Paid","Paid","Paid","Pending","Refunded"]),
            "amount_paid":      round(random.uniform(500, 3000), 2),
            "registration_date": p["registered_at"],
            "kit_collected":    random.choice(["Yes","No","No"]),
        })
    return registrations

def generate_results(registrations):
    results = []
    for reg in registrations:
        if random.random() < 0.75:   # 75% completion rate
            finish_h = random.randint(2, 6)
            finish_m = random.randint(0, 59)
            finish_s = random.randint(0, 59)
            results.append({
                "result_id":        f"RES{str(uuid.uuid4().int)[:10]}",
                "registration_id":  reg["registration_id"],
                "finish_time":      f"{finish_h:02d}:{finish_m:02d}:{finish_s:02d}",
                "finish_time_secs": finish_h*3600 + finish_m*60 + finish_s,
                "position_overall": random.randint(1, 1000),
                "position_category":random.randint(1, 200),
                "pace_per_km":      round(random.uniform(4.5, 9.0), 2),
                "status":           random.choice(["Finished","Finished","Finished","DNF","DNS"]),
                "remarks":          maybe_dirty(random.choice(["","Personal Best","Course Record","","First Timer"]), blank_prob=0.6),
            })
    return results

def write_csv(data, path, fieldnames):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(data)
    print(f"  ✔ Written {len(data)} rows → {path}")

if __name__ == "__main__":
    print("🏃 Generating synthetic marathon data...")

    participants  = generate_participants(1050)
    registrations = generate_registrations(participants)
    results       = generate_results(registrations)

    write_csv(participants,  "data/raw/participants.csv",   participants[0].keys())
    write_csv(EVENTS,        "data/raw/events.csv",         EVENTS[0].keys())
    write_csv(registrations, "data/raw/registrations.csv",  registrations[0].keys())
    write_csv(results,       "data/raw/results.csv",        results[0].keys())

    print(f"\n✅ Dataset generated: {len(participants)} participants, "
          f"{len(registrations)} registrations, {len(results)} results")
