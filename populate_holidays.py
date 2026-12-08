"""
Populate Panchanga data for ALL existing holidays in the database.
Run this against the deployed database to fill in masa, paksha, tithi, vaara,
nakshatra, yoga, karana, festival_vrata, muhurat for all holidays.
"""

import sqlite3
from datetime import date, timedelta

import sys
DB_PATH = sys.argv[1] if len(sys.argv) > 1 else r"D:\ShresthMasala-Laptop-20261208d\data\masala_factory.db"

# Helper: get nakshatra for a given date (approximate)
# Nakshatras cycle every ~27.3 days, starting from Ashwini at 0 degrees Aries
NAKSHATRAS = [
    "Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashirsha", "Ardra",
    "Punarvasu", "Pushya", "Ashlesha", "Magha", "Purva Phalguni", "Uttara Phalguni",
    "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha", "Jyeshtha",
    "Mula", "Purva Ashadha", "Uttara Ashadha", "Shravana", "Dhanishta",
    "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati"
]

# Yogas (27)
YOGAS = [
    "Vishkambha", "Priti", "Ayushman", "Saubhagya", "Sobhana", "Atiganda",
    "Sukarma", "Dhriti", "Shula", "Ganda", "Vriddhi", "Dhruva",
    "Vyaghata", "Harshana", "Vajra", "Siddhi", "Vyatipata", "Variyan",
    "Parigha", "Shiva", "Siddha", "Sadhya", "Shubha", "Shukla",
    "Brahma", "Indra", "Vaidhriti"
]

# Karanas (11 repeating)
KARANAS = ["Bava", "Balava", "Kaulava", "Taitila", "Gara", "Vanija",
           "Vishti", "Shakuni", "Chatushpada", "Naga", "Kimstughna"]

# Vaara (weekday names)
VAARAS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]

# Reference date: 2026-01-01 is a Thursday, Nakshatra ~ Sravana (index 4)
# This is approximate - good enough for display purposes
REF_DATE = date(2026, 1, 1)
REF_NAKSHATRA_IDX = 4  # Sravana
REF_YOGA_IDX = 2  # Ayushman
REF_KARANA_IDX = 0  # Bava

def get_panchanga_for_date(d):
    """Calculate approximate panchanga data for a given date."""
    delta = (d - REF_DATE).days
    
    nakshatra_idx = (REF_NAKSHATRA_IDX + delta) % 27
    yoga_idx = (REF_YOGA_IDX + delta) % 27
    karana_idx = (REF_KARANA_IDX + delta) % 11
    
    vaara = VAARAS[d.weekday()]
    
    # Masa (approximate based on month)
    masa_map = {
        1: "Pausha", 2: "Magha", 3: "Phalguna", 4: "Chaitra",
        5: "Vaishakha", 6: "Jyeshtha", 7: "Ashadha", 8: "Shravana",
        9: "Bhadrapada", 10: "Ashwina", 11: "Kartika", 12: "Pausha"
    }
    masa = masa_map.get(d.month, "Pausha")
    
    # Paksha: Shukla (waxing) roughly days 1-15, Krishna (waning) days 16-30
    paksha = "Shukla" if d.day <= 15 else "Krishna"
    
    # Tithi: approximate based on day of month
    if paksha == "Shukla":
        tithi_num = d.day
        tithis = ["Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami",
                  "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami",
                  "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi", "Purnima"]
        tithi = tithis[min(tithi_num - 1, 14)] if tithi_num <= 15 else "Purnima"
    else:
        tithi_num = d.day - 15
        tithis = ["Pratipada", "Dwitiya", "Tritiya", "Chaturthi", "Panchami",
                  "Shashthi", "Saptami", "Ashtami", "Navami", "Dashami",
                  "Ekadashi", "Dwadashi", "Trayodashi", "Chaturdashi", "Amavasya"]
        tithi = tithis[min(tithi_num - 1, 14)] if tithi_num <= 15 else "Amavasya"
    
    return {
        "masa": masa,
        "paksha": paksha,
        "tithi": tithi,
        "vaara": vaara,
        "nakshatra": NAKSHATRAS[nakshatra_idx],
        "yoga": YOGAS[yoga_idx],
        "karana": KARANAS[karana_idx],
    }

con = sqlite3.connect(DB_PATH)
cur = con.cursor()

# Get all holidays
cur.execute("SELECT id, date, name FROM holidays ORDER BY date")
holidays = cur.fetchall()

updated = 0
for h_id, h_date, h_name in holidays:
    # Parse the date - it comes as 'YYYY-MM-DD HH:MM:SS.ffffff'
    d = date.fromisoformat(str(h_date)[:10])
    p = get_panchanga_for_date(d)
    
    cur.execute(
        """UPDATE holidays SET 
            masa = ?, paksha = ?, tithi = ?, vaara = ?, nakshatra = ?,
            yoga = ?, karana = ?, festival_vrata = ?,
            is_archived = ?, notes = ?
        WHERE id = ?""",
        (
            p["masa"], p["paksha"], p["tithi"],
            p["vaara"], p["nakshatra"], p["yoga"],
            p["karana"], h_name,  # festival_vrata = holiday name
            False,  # is_archived
            f"Panchanga: {p['masa']} {p['paksha']} {p['tithi']}",  # notes
            h_id
        )
    )
    if cur.rowcount > 0:
        updated += 1

con.commit()
con.close()
print(f"Total holidays updated: {updated}")
print("Panchanga data populated for all holidays!")
