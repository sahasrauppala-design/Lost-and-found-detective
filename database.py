"""
database.py — SQLite Database Helper for Lost & Found Detective

This file handles all communication with our SQLite database (`lost_and_found.db`).
SQLite stores the entire database in a single local file, so we don't need to
install or run a separate database server.
"""

import sqlite3
from datetime import datetime, timedelta


CATEGORIES = [
    "Electronics",
    "Bottles & Cups",
    "Keys & IDs",
    "Bags & Books",
    "Clothing & Wearables",
    "Accessories",
    "Other",
]

CAMPUS_LOCATIONS = [
    "Main Library",
    "Student Union / Cafeteria",
    "Science Building",
    "Engineering Hall",
    "Sports Complex / Gym",
    "Auditorium",
    "Parking Lot / Bus Stop",
    "Hostel / Dormitory",
]


def get_connection(db_path: str) -> sqlite3.Connection:
    """Open a connection to the SQLite database with dictionary-like row access."""
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str, seed: bool = True) -> None:
    """Create the database tables if they do not exist yet."""
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                report_type TEXT NOT NULL CHECK(report_type IN ('lost', 'found')),
                item_name TEXT NOT NULL,
                category TEXT NOT NULL,
                description TEXT NOT NULL,
                event_date TEXT NOT NULL,
                location TEXT NOT NULL,
                photo_filename TEXT,
                reporter_name TEXT NOT NULL,
                reporter_contact TEXT NOT NULL,
                holding_location TEXT DEFAULT '',
                verification_clue TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'open'
                    CHECK(status IN ('open', 'pending_verification', 'returned')),
                returned_to TEXT DEFAULT '',
                returned_at TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS claims (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_item_id INTEGER NOT NULL,
                matched_item_id INTEGER,
                claimant_name TEXT NOT NULL,
                claimant_contact TEXT NOT NULL,
                verification_answer TEXT NOT NULL,
                proof_photo TEXT DEFAULT '',
                clue_match_score INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending', 'approved', 'rejected')),
                reviewer_note TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                reviewed_at TEXT DEFAULT '',
                FOREIGN KEY (target_item_id) REFERENCES items(id) ON DELETE CASCADE,
                FOREIGN KEY (matched_item_id) REFERENCES items(id) ON DELETE SET NULL
            );
            """
        )
        conn.commit()

        if seed:
            count = conn.execute("SELECT COUNT(*) FROM items").fetchone()[0]
            if count == 0:
                seed_sample_data(conn)
    finally:
        conn.close()


def seed_sample_data(conn: sqlite3.Connection) -> None:
    """Add starter campus items so a new user immediately sees how the app works."""
    today = datetime.now().date()
    d_minus_3 = (today - timedelta(days=3)).isoformat()
    d_minus_2 = (today - timedelta(days=2)).isoformat()
    d_minus_1 = (today - timedelta(days=1)).isoformat()
    now_str = datetime.now().isoformat(timespec="seconds")

    sample_items = [
        (
            "lost",
            "Blue Hydro Flask Water Bottle",
            "Bottles & Cups",
            "32oz navy blue insulated stainless steel water bottle with a silver cap and a small dent near the bottom.",
            d_minus_3,
            "Main Library - 2nd Floor Quiet Zone",
            None,
            "Aarav Sharma",
            "aarav.s@college.edu",
            "",
            "Has a round yellow coding club sticker on the bottom",
            "open",
            now_str,
        ),
        (
            "found",
            "Navy Insulated Water Bottle (32oz)",
            "Bottles & Cups",
            "Found a dark blue metal Hydro Flask bottle left under a study desk. Has a silver screw lid and minor bottom dent.",
            d_minus_2,
            "Main Library",
            None,
            "Maya Lin",
            "maya.l@college.edu",
            "Main Library Front Help Desk",
            "Yellow circular sticker underneath saying CodeClub",
            "open",
            now_str,
        ),
        (
            "lost",
            "Silver Apple AirPods Pro Case",
            "Electronics",
            "White AirPods Pro charging case inside a matte black silicone cover with a carabiner clip attached.",
            d_minus_2,
            "Student Union / Cafeteria",
            None,
            "Jordan Lee",
            "jordan.lee@college.edu",
            "",
            "Engraved initials JL inside the lid and black matte sleeve",
            "open",
            now_str,
        ),
        (
            "found",
            "Wireless Earbuds in Black Silicone Cover",
            "Electronics",
            "Found white wireless earbuds charging case wrapped in a dark black protective silicone case with a metal clip.",
            d_minus_1,
            "Student Union / Cafeteria",
            None,
            "Campus Security",
            "security@college.edu",
            "Campus Security Office (Room 102)",
            "Initials JL engraved inside the white lid",
            "open",
            now_str,
        ),
        (
            "lost",
            "Black Casio Scientific Calculator",
            "Electronics",
            "Casio fx-991EX scientific calculator with a faded white name label on the sliding cover.",
            d_minus_1,
            "Engineering Hall - Room 204",
            None,
            "Priya Patel",
            "priya.p@college.edu",
            "",
            "Name Priya written in silver marker behind the battery cover",
            "open",
            now_str,
        ),
        (
            "found",
            "Red Campus Hoodie (Size M)",
            "Clothing & Wearables",
            "Maroon/red pullover college sweatshirt left on the bleachers after evening basketball practice.",
            d_minus_1,
            "Sports Complex / Gym",
            None,
            "Coach Davis",
            "athletics@college.edu",
            "Gym Equipment Counter",
            "Small paint spot on left cuff",
            "open",
            now_str,
        ),
    ]

    conn.executemany(
        """
        INSERT INTO items (
            report_type, item_name, category, description, event_date,
            location, photo_filename, reporter_name, reporter_contact,
            holding_location, verification_clue, status, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        sample_items,
    )
    conn.commit()


def create_item(db_path: str, data: dict) -> int:
    """Insert a new lost or found item report and return its new ID."""
    conn = get_connection(db_path)
    try:
        now_str = datetime.now().isoformat(timespec="seconds")
        cursor = conn.execute(
            """
            INSERT INTO items (
                report_type, item_name, category, description, event_date,
                location, photo_filename, reporter_name, reporter_contact,
                holding_location, verification_clue, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
            """,
            (
                data["report_type"],
                data["item_name"].strip(),
                data["category"].strip(),
                data["description"].strip(),
                data["event_date"].strip(),
                data["location"].strip(),
                data.get("photo_filename"),
                data["reporter_name"].strip(),
                data["reporter_contact"].strip(),
                data.get("holding_location", "").strip(),
                data.get("verification_clue", "").strip(),
                now_str,
            ),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_all_items(
    db_path: str,
    report_type: str = "",
    status: str = "",
    category: str = "",
    search: str = "",
) -> list[dict]:
    """Fetch items from SQLite with optional filtering by type, status, category, or search text."""
    conn = get_connection(db_path)
    try:
        query = "SELECT * FROM items WHERE 1=1"
        params = []

        if report_type in ("lost", "found"):
            query += " AND report_type = ?"
            params.append(report_type)

        if status in ("open", "pending_verification", "returned"):
            query += " AND status = ?"
            params.append(status)

        if category and category != "All":
            query += " AND category = ?"
            params.append(category)

        if search.strip():
            like_term = f"%{search.strip()}%"
            query += (
                " AND (item_name LIKE ? OR description LIKE ? OR location LIKE ? OR category LIKE ?)"
            )
            params.extend([like_term, like_term, like_term, like_term])

        query += " ORDER BY id DESC"
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_item_by_id(db_path: str, item_id: int) -> dict | None:
    """Fetch a single item by its ID, or return None if not found."""
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def create_claim(db_path: str, data: dict) -> int:
    """
    Record an ownership verification claim on an item before it can be returned.
    Marks the target item as 'pending_verification' while the claim is reviewed.
    """
    conn = get_connection(db_path)
    try:
        now_str = datetime.now().isoformat(timespec="seconds")
        cursor = conn.execute(
            """
            INSERT INTO claims (
                target_item_id, matched_item_id, claimant_name, claimant_contact,
                verification_answer, proof_photo, clue_match_score, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)
            """,
            (
                data["target_item_id"],
                data.get("matched_item_id"),
                data["claimant_name"].strip(),
                data["claimant_contact"].strip(),
                data["verification_answer"].strip(),
                data.get("proof_photo", ""),
                int(data.get("clue_match_score", 0)),
                now_str,
            ),
        )
        conn.execute(
            """
            UPDATE items
            SET status = 'pending_verification'
            WHERE id = ? AND status != 'returned'
            """,
            (data["target_item_id"],),
        )
        conn.commit()
        return cursor.lastrowid
    finally:
        conn.close()


def get_claim_by_id(db_path: str, claim_id: int) -> dict | None:
    """Fetch a single verification claim along with target and matched item details."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT c.*,
                   t.item_name AS target_item_name,
                   t.report_type AS target_report_type,
                   t.description AS target_description,
                   t.location AS target_location,
                   t.event_date AS target_event_date,
                   t.photo_filename AS target_photo,
                   t.verification_clue AS target_clue,
                   t.holding_location AS target_holding_location,
                   t.status AS target_status,
                   m.item_name AS matched_item_name,
                   m.report_type AS matched_report_type
            FROM claims c
            JOIN items t ON c.target_item_id = t.id
            LEFT JOIN items m ON c.matched_item_id = m.id
            WHERE c.id = ?
            """,
            (claim_id,),
        ).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def get_claims_for_item(db_path: str, item_id: int) -> list[dict]:
    """Fetch all verification claims submitted for a specific item."""
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT * FROM claims
            WHERE target_item_id = ? OR matched_item_id = ?
            ORDER BY id DESC
            """,
            (item_id, item_id),
        ).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def get_all_claims(db_path: str, status: str = "") -> list[dict]:
    """Fetch all ownership verification claims across the platform."""
    conn = get_connection(db_path)
    try:
        query = """
            SELECT c.*,
                   t.item_name AS target_item_name,
                   t.report_type AS target_report_type,
                   t.location AS target_location,
                   t.photo_filename AS target_photo,
                   t.verification_clue AS target_clue,
                   t.status AS target_status
            FROM claims c
            JOIN items t ON c.target_item_id = t.id
        """
        params = []
        if status in ("pending", "approved", "rejected"):
            query += " WHERE c.status = ?"
            params.append(status)
        query += " ORDER BY c.id DESC"
        rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]
    finally:
        conn.close()


def approve_claim(db_path: str, claim_id: int, reviewer_note: str = "") -> bool:
    """
    Approve an ownership verification claim and mark the item (and linked match,
    if any) as 'returned'. Rejects any other pending claims on the same item.
    """
    conn = get_connection(db_path)
    try:
        claim = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if not claim or claim["status"] != "pending":
            return False

        now_str = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            UPDATE claims
            SET status = 'approved', reviewer_note = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (reviewer_note.strip(), now_str, claim_id),
        )
        # Reject competing pending claims for the same target item
        conn.execute(
            """
            UPDATE claims
            SET status = 'rejected',
                reviewer_note = 'Another claimant passed ownership verification.',
                reviewed_at = ?
            WHERE target_item_id = ? AND id != ? AND status = 'pending'
            """,
            (now_str, claim["target_item_id"], claim_id),
        )
        # Mark target item returned
        conn.execute(
            """
            UPDATE items
            SET status = 'returned', returned_to = ?, returned_at = ?
            WHERE id = ?
            """,
            (claim["claimant_name"], now_str, claim["target_item_id"]),
        )
        # If linked to a matching lost/found item, mark that returned too
        if claim["matched_item_id"]:
            conn.execute(
                """
                UPDATE items
                SET status = 'returned', returned_to = ?, returned_at = ?
                WHERE id = ?
                """,
                (claim["claimant_name"], now_str, claim["matched_item_id"]),
            )
        conn.commit()
        return True
    finally:
        conn.close()


def reject_claim(db_path: str, claim_id: int, reviewer_note: str = "") -> bool:
    """Reject a verification claim and restore the item to 'open' if no pending claims remain."""
    conn = get_connection(db_path)
    try:
        claim = conn.execute("SELECT * FROM claims WHERE id = ?", (claim_id,)).fetchone()
        if not claim or claim["status"] != "pending":
            return False

        now_str = datetime.now().isoformat(timespec="seconds")
        conn.execute(
            """
            UPDATE claims
            SET status = 'rejected', reviewer_note = ?, reviewed_at = ?
            WHERE id = ?
            """,
            (reviewer_note.strip(), now_str, claim_id),
        )
        remaining_pending = conn.execute(
            """
            SELECT COUNT(*) FROM claims
            WHERE target_item_id = ? AND status = 'pending'
            """,
            (claim["target_item_id"],),
        ).fetchone()[0]

        if remaining_pending == 0:
            conn.execute(
                """
                UPDATE items
                SET status = 'open'
                WHERE id = ? AND status = 'pending_verification'
                """,
                (claim["target_item_id"],),
            )
        conn.commit()
        return True
    finally:
        conn.close()


def get_stats(db_path: str) -> dict:
    """Return summary counts for the home page dashboard."""
    conn = get_connection(db_path)
    try:
        lost_count = conn.execute(
            "SELECT COUNT(*) FROM items WHERE report_type = 'lost' AND status != 'returned'"
        ).fetchone()[0]
        found_count = conn.execute(
            "SELECT COUNT(*) FROM items WHERE report_type = 'found' AND status != 'returned'"
        ).fetchone()[0]
        returned_count = conn.execute(
            "SELECT COUNT(*) FROM items WHERE status = 'returned'"
        ).fetchone()[0]
        pending_claims = conn.execute(
            "SELECT COUNT(*) FROM claims WHERE status = 'pending'"
        ).fetchone()[0]
        return {
            "lost_count": lost_count,
            "found_count": found_count,
            "returned_count": returned_count,
            "pending_claims": pending_claims,
        }
    finally:
        conn.close()
