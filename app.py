"""
app.py — Main Flask Web Application for Lost & Found Detective

Run this file with:
    python app.py
Then open http://127.0.0.1:5000 in your web browser.
"""

from datetime import date
import os
import uuid

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)
from werkzeug.utils import secure_filename

import database as db
import matcher


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}


def is_allowed_file(filename: str) -> bool:
    """Return True if the uploaded filename has a supported image extension."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def save_uploaded_photo(file_storage, upload_folder: str) -> tuple[str | None, str | None]:
    """
    Validate and save an uploaded image file safely using a unique filename.
    Returns (saved_filename, error_message).
    """
    if not file_storage or not file_storage.filename:
        return None, None

    if not is_allowed_file(file_storage.filename):
        return None, "Please upload a valid image file (PNG, JPG, JPEG, GIF, or WEBP)."

    os.makedirs(upload_folder, exist_ok=True)
    safe_name = secure_filename(file_storage.filename)
    unique_name = f"{uuid.uuid4().hex[:12]}_{safe_name}"
    file_path = os.path.join(upload_folder, unique_name)
    file_storage.save(file_path)
    return unique_name, None


def create_app(test_config: dict | None = None) -> Flask:
    """Application factory that configures Flask, SQLite, and all routes."""
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY="college-lost-and-found-detective-secret",
        DATABASE=os.path.join(BASE_DIR, "lost_and_found.db"),
        UPLOAD_FOLDER=os.path.join(BASE_DIR, "static", "uploads"),
        MAX_CONTENT_LENGTH=5 * 1024 * 1024,  # 5 MB upload limit
        SEED_DB=True,
    )

    if test_config:
        app.config.update(test_config)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    db.init_db(app.config["DATABASE"], seed=app.config["SEED_DB"])

    # ---------- Feature 1: Home Page ----------
    @app.route("/")
    def index():
        all_items = db.get_all_items(app.config["DATABASE"])
        stats = db.get_stats(app.config["DATABASE"])
        matches = matcher.find_all_matches(
            all_items,
            upload_folder=app.config["UPLOAD_FOLDER"],
            min_score=30,
        )
        stats["match_count"] = len(matches)
        return render_template(
            "index.html",
            stats=stats,
            recent_items=all_items[:6],
            top_matches=matches[:3],
        )

    # ---------- Features 2, 3, 4, 5: Report Lost & Found Items + Photo Upload ----------
    def handle_report_form(report_type: str):
        if request.method == "POST":
            item_name = request.form.get("item_name", "").strip()
            category = request.form.get("category", "").strip()
            description = request.form.get("description", "").strip()
            event_date = request.form.get("event_date", "").strip()
            location = request.form.get("location", "").strip()
            reporter_name = request.form.get("reporter_name", "").strip()
            reporter_contact = request.form.get("reporter_contact", "").strip()
            holding_location = request.form.get("holding_location", "").strip()
            verification_clue = request.form.get("verification_clue", "").strip()

            errors = []
            if not item_name:
                errors.append("Item name is required.")
            if category not in db.CATEGORIES:
                errors.append("Please choose a valid category.")
            if not description:
                errors.append("Please add a brief description of the item.")
            if not event_date:
                errors.append("Please provide the date.")
            if not location:
                errors.append("Please provide the campus location.")
            if not reporter_name or not reporter_contact:
                errors.append("Your name and contact email/phone are required.")

            photo_filename, photo_error = save_uploaded_photo(
                request.files.get("photo"),
                app.config["UPLOAD_FOLDER"],
            )
            if photo_error:
                errors.append(photo_error)

            if errors:
                for err in errors:
                    flash(err, "error")
                return render_template(
                    "report_form.html",
                    report_type=report_type,
                    categories=db.CATEGORIES,
                    campus_locations=db.CAMPUS_LOCATIONS,
                    today=date.today().isoformat(),
                    form_data=request.form,
                ), 400

            new_id = db.create_item(
                app.config["DATABASE"],
                {
                    "report_type": report_type,
                    "item_name": item_name,
                    "category": category,
                    "description": description,
                    "event_date": event_date,
                    "location": location,
                    "photo_filename": photo_filename,
                    "reporter_name": reporter_name,
                    "reporter_contact": reporter_contact,
                    "holding_location": holding_location,
                    "verification_clue": verification_clue,
                },
            )

            # Immediately check if the AI Detective found potential matches
            created_item = db.get_item_by_id(app.config["DATABASE"], new_id)
            all_items = db.get_all_items(app.config["DATABASE"])
            quick_matches = matcher.find_matches_for_item(
                created_item,
                all_items,
                upload_folder=app.config["UPLOAD_FOLDER"],
                min_score=35,
            )

            if quick_matches:
                flash(
                    f"Report submitted! Detective AI found {len(quick_matches)} possible match(es) — see below.",
                    "success",
                )
            else:
                flash("Report submitted! We will check for matches as new items arrive.", "success")

            return redirect(url_for("item_detail", item_id=new_id))

        return render_template(
            "report_form.html",
            report_type=report_type,
            categories=db.CATEGORIES,
            campus_locations=db.CAMPUS_LOCATIONS,
            today=date.today().isoformat(),
            form_data={},
        )

    @app.route("/report/lost", methods=["GET", "POST"])
    def report_lost():
        return handle_report_form("lost")

    @app.route("/report/found", methods=["GET", "POST"])
    def report_found():
        return handle_report_form("found")

    # ---------- Feature 6: Display All Lost & Found Items ----------
    @app.route("/items")
    def list_items():
        report_type = request.args.get("type", "").strip()
        status = request.args.get("status", "").strip()
        category = request.args.get("category", "All").strip()
        search = request.args.get("q", "").strip()

        items = db.get_all_items(
            app.config["DATABASE"],
            report_type=report_type,
            status=status,
            category=category,
            search=search,
        )
        return render_template(
            "items.html",
            items=items,
            categories=db.CATEGORIES,
            selected_type=report_type,
            selected_status=status,
            selected_category=category,
            search_query=search,
        )

    @app.route("/items/<int:item_id>")
    def item_detail(item_id: int):
        item = db.get_item_by_id(app.config["DATABASE"], item_id)
        if not item:
            abort(404)

        all_items = db.get_all_items(app.config["DATABASE"])
        item_matches = matcher.find_matches_for_item(
            item,
            all_items,
            upload_folder=app.config["UPLOAD_FOLDER"],
            min_score=25,
            limit=5,
        )
        claims = db.get_claims_for_item(app.config["DATABASE"], item_id)
        return render_template(
            "item_detail.html",
            item=item,
            matches=item_matches,
            claims=claims,
        )

    # ---------- Features 7 & 8: AI-Assisted Matching + Similarity Scores ----------
    @app.route("/matches")
    def view_matches():
        confidence_filter = request.args.get("confidence", "All").strip()
        all_items = db.get_all_items(app.config["DATABASE"])
        matches = matcher.find_all_matches(
            all_items,
            upload_folder=app.config["UPLOAD_FOLDER"],
            min_score=25,
        )
        if confidence_filter in ("High", "Medium", "Low"):
            matches = [m for m in matches if m["confidence"] == confidence_filter]

        return render_template(
            "matches.html",
            matches=matches,
            confidence_filter=confidence_filter,
        )

    # ---------- Feature 9: Ownership Verification Before Returning an Item ----------
    @app.route("/verify/<int:item_id>", methods=["GET", "POST"])
    def verify_ownership(item_id: int):
        item = db.get_item_by_id(app.config["DATABASE"], item_id)
        if not item:
            abort(404)

        matched_id_raw = request.values.get("matched_id", "").strip()
        matched_item = None
        if matched_id_raw.isdigit():
            matched_item = db.get_item_by_id(app.config["DATABASE"], int(matched_id_raw))

        if request.method == "POST":
            if item["status"] == "returned":
                flash("This item has already been verified and returned.", "info")
                return redirect(url_for("item_detail", item_id=item_id))

            claimant_name = request.form.get("claimant_name", "").strip()
            claimant_contact = request.form.get("claimant_contact", "").strip()
            verification_answer = request.form.get("verification_answer", "").strip()

            errors = []
            if not claimant_name or not claimant_contact:
                errors.append("Your name and contact details are required.")
            if len(verification_answer) < 5:
                errors.append(
                    "Please describe specific identifying details (at least 5 characters) to prove ownership."
                )

            proof_filename, photo_error = save_uploaded_photo(
                request.files.get("proof_photo"),
                app.config["UPLOAD_FOLDER"],
            )
            if photo_error:
                errors.append(photo_error)

            if errors:
                for err in errors:
                    flash(err, "error")
                claims = db.get_claims_for_item(app.config["DATABASE"], item_id)
                return render_template(
                    "verify.html",
                    item=item,
                    matched_item=matched_item,
                    claims=claims,
                    form_data=request.form,
                ), 400

            clue_score = matcher.score_verification_answer(
                item.get("verification_clue", ""),
                item.get("description", ""),
                verification_answer,
            )

            db.create_claim(
                app.config["DATABASE"],
                {
                    "target_item_id": item_id,
                    "matched_item_id": matched_item["id"] if matched_item else None,
                    "claimant_name": claimant_name,
                    "claimant_contact": claimant_contact,
                    "verification_answer": verification_answer,
                    "proof_photo": proof_filename or "",
                    "clue_match_score": clue_score,
                },
            )

            flash(
                "Ownership verification submitted! Review the verification details below before approving the return.",
                "success",
            )
            return redirect(url_for("verify_ownership", item_id=item_id))

        claims = db.get_claims_for_item(app.config["DATABASE"], item_id)
        return render_template(
            "verify.html",
            item=item,
            matched_item=matched_item,
            claims=claims,
            form_data={},
        )

    @app.route("/verifications")
    def verification_queue():
        status_filter = request.args.get("status", "").strip()
        claims = db.get_all_claims(app.config["DATABASE"], status=status_filter)
        return render_template(
            "verifications.html",
            claims=claims,
            status_filter=status_filter,
        )

    @app.route("/claims/<int:claim_id>/approve", methods=["POST"])
    def approve_claim_route(claim_id: int):
        claim = db.get_claim_by_id(app.config["DATABASE"], claim_id)
        if not claim:
            abort(404)

        reviewer_note = request.form.get("reviewer_note", "Ownership verified and approved.")
        if db.approve_claim(app.config["DATABASE"], claim_id, reviewer_note=reviewer_note):
            flash(
                f"Ownership verified! '{claim['target_item_name']}' is now marked as Returned to {claim['claimant_name']}.",
                "success",
            )
        else:
            flash("This verification claim was already processed.", "info")

        return redirect(url_for("item_detail", item_id=claim["target_item_id"]))

    @app.route("/claims/<int:claim_id>/reject", methods=["POST"])
    def reject_claim_route(claim_id: int):
        claim = db.get_claim_by_id(app.config["DATABASE"], claim_id)
        if not claim:
            abort(404)

        reviewer_note = request.form.get("reviewer_note", "Submitted details did not match.")
        if db.reject_claim(app.config["DATABASE"], claim_id, reviewer_note=reviewer_note):
            flash("Verification claim rejected. Item remains open for its true owner.", "info")
        else:
            flash("This verification claim was already processed.", "info")

        return redirect(url_for("verify_ownership", item_id=claim["target_item_id"]))

    @app.errorhandler(404)
    def page_not_found(_error):
        return render_template("404.html"), 404

    return app


if __name__ == "__main__":
    application = create_app()
    application.run(debug=True, host="127.0.0.1", port=5000)
