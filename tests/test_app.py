"""
tests/test_app.py — Automated End-to-End Tests for Lost & Found Detective

Run with:
    .\\venv\\Scripts\\python.exe -m unittest discover -s tests -v
"""

import io
import os
import tempfile
import unittest

from PIL import Image

from app import create_app
import database as db
import matcher


def make_test_png_bytes(color=(30, 90, 200)) -> bytes:
    """Create a small in-memory PNG image for testing photo uploads."""
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=color)
    img.save(buf, format="PNG")
    buf.seek(0)
    return buf.getvalue()


class LostAndFoundDetectiveTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test.db")
        self.upload_dir = os.path.join(self.temp_dir.name, "uploads")
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": self.db_path,
                "UPLOAD_FOLDER": self.upload_dir,
                "SEED_DB": False,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_01_home_page_loads(self):
        resp = self.client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Lost &amp; Found Detective", resp.data)
        self.assertIn(b"Report Lost Item", resp.data)
        self.assertIn(b"Report Found Item", resp.data)

    def test_02_report_lost_and_found_with_photo_upload(self):
        lost_photo = (io.BytesIO(make_test_png_bytes((20, 70, 180))), "blue_bottle.png")
        resp_lost = self.client.post(
            "/report/lost",
            data={
                "item_name": "Blue Hydro Flask Bottle",
                "category": "Bottles & Cups",
                "event_date": "2026-12-09",
                "location": "Main Library 2nd Floor",
                "description": "Navy blue 32oz insulated water bottle with silver cap.",
                "verification_clue": "Yellow coding club sticker on the bottom",
                "reporter_name": "Aarav",
                "reporter_contact": "aarav@college.edu",
                "photo": lost_photo,
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(resp_lost.status_code, 200)
        self.assertIn(b"Blue Hydro Flask Bottle", resp_lost.data)

        found_photo = (io.BytesIO(make_test_png_bytes((25, 75, 185))), "found_flask.png")
        resp_found = self.client.post(
            "/report/found",
            data={
                "item_name": "Navy Insulated Water Bottle",
                "category": "Bottles & Cups",
                "event_date": "2026-12-10",
                "location": "Main Library",
                "description": "Dark blue stainless hydro flask left near study desk.",
                "holding_location": "Library Help Desk",
                "verification_clue": "Round yellow coding club sticker underneath",
                "reporter_name": "Maya",
                "reporter_contact": "maya@college.edu",
                "photo": found_photo,
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(resp_found.status_code, 200)
        self.assertIn(b"Navy Insulated Water Bottle", resp_found.data)

        # Verify uploaded photos actually exist on disk
        uploaded_files = os.listdir(self.upload_dir)
        self.assertEqual(len(uploaded_files), 2)

    def test_03_reject_invalid_photo_extension(self):
        bad_file = (io.BytesIO(b"not an image"), "malware.exe")
        resp = self.client.post(
            "/report/lost",
            data={
                "item_name": "Keys",
                "category": "Keys & IDs",
                "event_date": "2026-12-10",
                "location": "Cafeteria",
                "description": "Silver dorm keys on red lanyard.",
                "reporter_name": "Sam",
                "reporter_contact": "sam@college.edu",
                "photo": bad_file,
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn(b"valid image file", resp.data)

    def test_04_list_and_filter_items(self):
        db.create_item(
            self.db_path,
            {
                "report_type": "lost",
                "item_name": "Black Laptop Charger",
                "category": "Electronics",
                "description": "65W USB-C charger left in room 101.",
                "event_date": "2026-12-09",
                "location": "Science Building",
                "reporter_name": "Riya",
                "reporter_contact": "riya@college.edu",
            },
        )
        db.create_item(
            self.db_path,
            {
                "report_type": "found",
                "item_name": "Red Campus Hoodie",
                "category": "Clothing & Wearables",
                "description": "Medium maroon hoodie found on bench.",
                "event_date": "2026-12-10",
                "location": "Sports Complex",
                "reporter_name": "Leo",
                "reporter_contact": "leo@college.edu",
            },
        )

        all_resp = self.client.get("/items")
        self.assertIn(b"Black Laptop Charger", all_resp.data)
        self.assertIn(b"Red Campus Hoodie", all_resp.data)

        lost_only = self.client.get("/items?type=lost")
        self.assertIn(b"Black Laptop Charger", lost_only.data)
        self.assertNotIn(b"Red Campus Hoodie", lost_only.data)

        search_resp = self.client.get("/items?q=Hoodie")
        self.assertIn(b"Red Campus Hoodie", search_resp.data)
        self.assertNotIn(b"Black Laptop Charger", search_resp.data)

    def test_05_ai_matching_and_similarity_scores(self):
        self.test_02_report_lost_and_found_with_photo_upload()

        # Add an unrelated item that should score low or not match
        db.create_item(
            self.db_path,
            {
                "report_type": "found",
                "item_name": "Brown Leather Wallet",
                "category": "Accessories",
                "description": "Small brown wallet with transit card.",
                "event_date": "2026-12-01",
                "location": "Parking Lot",
                "reporter_name": "Chris",
                "reporter_contact": "chris@college.edu",
            },
        )

        items = db.get_all_items(self.db_path)
        matches = matcher.find_all_matches(items, upload_folder=self.upload_dir, min_score=25)
        self.assertTrue(len(matches) >= 1)
        top_match = matches[0]
        self.assertEqual(top_match["lost_item"]["item_name"], "Blue Hydro Flask Bottle")
        self.assertEqual(top_match["found_item"]["item_name"], "Navy Insulated Water Bottle")
        self.assertGreaterEqual(top_match["score"], 70)
        self.assertEqual(top_match["confidence"], "High")
        self.assertIsNotNone(top_match["breakdown"]["photo"])

        resp = self.client.get("/matches")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"% Match", resp.data)
        self.assertIn(b"High Confidence", resp.data)

    def test_06_ownership_verification_before_return(self):
        lost_id = db.create_item(
            self.db_path,
            {
                "report_type": "lost",
                "item_name": "AirPods Pro Case",
                "category": "Electronics",
                "description": "White AirPods Pro case in black silicone cover.",
                "event_date": "2026-12-09",
                "location": "Student Union",
                "reporter_name": "Jordan",
                "reporter_contact": "jordan@college.edu",
                "verification_clue": "Initials JL engraved inside lid",
            },
        )
        found_id = db.create_item(
            self.db_path,
            {
                "report_type": "found",
                "item_name": "Wireless Earbuds in Black Cover",
                "category": "Electronics",
                "description": "Found white wireless earbuds case in dark silicone sleeve.",
                "event_date": "2026-12-10",
                "location": "Student Union",
                "holding_location": "Security Desk",
                "reporter_name": "Security",
                "reporter_contact": "security@college.edu",
                "verification_clue": "Engraved initials JL inside the white lid",
            },
        )

        # Public item detail must NOT expose the private verification clue text
        detail_resp = self.client.get(f"/items/{found_id}")
        self.assertNotIn(b"Engraved initials JL inside the white lid", detail_resp.data)

        # Submit a bogus verification claim first and reject it
        bad_claim_resp = self.client.post(
            f"/verify/{found_id}",
            data={
                "claimant_name": "Imposter",
                "claimant_contact": "fake@college.edu",
                "verification_answer": "It has a blue dragon sticker on top",
            },
            follow_redirects=True,
        )
        self.assertEqual(bad_claim_resp.status_code, 200)
        claims = db.get_claims_for_item(self.db_path, found_id)
        self.assertEqual(len(claims), 1)
        self.assertEqual(db.get_item_by_id(self.db_path, found_id)["status"], "pending_verification")

        self.client.post(f"/claims/{claims[0]['id']}/reject", follow_redirects=True)
        self.assertEqual(db.get_item_by_id(self.db_path, found_id)["status"], "open")

        # Submit valid owner verification linked with lost_id
        good_claim_resp = self.client.post(
            f"/verify/{found_id}",
            data={
                "matched_id": str(lost_id),
                "claimant_name": "Jordan Lee",
                "claimant_contact": "jordan@college.edu",
                "verification_answer": "It has my initials JL engraved inside the white lid.",
            },
            follow_redirects=True,
        )
        self.assertEqual(good_claim_resp.status_code, 200)

        claims = db.get_claims_for_item(self.db_path, found_id)
        valid_claim = claims[0]
        self.assertGreaterEqual(valid_claim["clue_match_score"], 60)

        # Approve verification -> both lost and found items become 'returned'
        approve_resp = self.client.post(
            f"/claims/{valid_claim['id']}/approve",
            follow_redirects=True,
        )
        self.assertEqual(approve_resp.status_code, 200)
        self.assertIn(b"Returned to", approve_resp.data)

        found_after = db.get_item_by_id(self.db_path, found_id)
        lost_after = db.get_item_by_id(self.db_path, lost_id)
        self.assertEqual(found_after["status"], "returned")
        self.assertEqual(found_after["returned_to"], "Jordan Lee")
        self.assertEqual(lost_after["status"], "returned")
        self.assertEqual(lost_after["returned_to"], "Jordan Lee")


if __name__ == "__main__":
    unittest.main()
