"""
matcher.py — AI-Assisted Detective Matching Engine

Compares Lost and Found items using multiple signals:
1. Text Similarity: TF-IDF + Cosine Similarity + synonym-aware keyword matching
   + fuzzy item-name matching.
2. Category Match: Exact category bonus.
3. Location Proximity: Campus building/area keyword overlap.
4. Date Proximity: How close in time the item was lost and found.
5. Photo Color Similarity (when both items have photos): RGB histogram comparison
   using Pillow.

Also includes a helper to score how well a claimant's ownership verification
answer matches the item's hidden verification clue.
"""

from collections import Counter
from datetime import datetime
from difflib import SequenceMatcher
import math
import os
import re

try:
    from PIL import Image
    PILLOW_AVAILABLE = True
except ImportError:
    PILLOW_AVAILABLE = False


STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "in", "into", "is", "it", "its", "lost", "found", "near", "of",
    "on", "or", "the", "this", "that", "to", "was", "with", "my", "some",
    "small", "item", "left", "under", "inside", "outside",
}

# Maps common campus synonyms to canonical terms so similar descriptions match
SYNONYMS = {
    "earbuds": "earphone",
    "airpods": "earphone",
    "headphones": "earphone",
    "headset": "earphone",
    "flask": "bottle",
    "hydroflask": "bottle",
    "tumbler": "bottle",
    "thermos": "bottle",
    "navy": "blue",
    "dark": "black",
    "maroon": "red",
    "crimson": "red",
    "crimsonred": "red",
    "sweatshirt": "hoodie",
    "jacket": "hoodie",
    "pullover": "hoodie",
    "cover": "case",
    "sleeve": "case",
    "pouch": "case",
    "silicone": "rubber",
    "clip": "carabiner",
    "laptop": "computer",
    "macbook": "computer",
    "notebook": "book",
    "backpack": "bag",
    "rucksack": "bag",
    "purse": "wallet",
    "spectacles": "glasses",
    "eyeglasses": "glasses",
    "sunglasses": "glasses",
    "specs": "glasses",
    "cellphone": "phone",
    "iphone": "phone",
    "android": "phone",
    "smartphone": "phone",
    "mobile": "phone",
    "keychain": "key",
    "keys": "key",
    "idcard": "id",
    "badge": "id",
}


def tokenize(text: str) -> list[str]:
    """Lowercase text, strip punctuation, remove stopwords, and normalize synonyms."""
    raw_tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    cleaned = []
    for token in raw_tokens:
        if len(token) <= 1 or token in STOPWORDS:
            continue
        # Basic plural singularization
        if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
            singular = token[:-1]
        else:
            singular = token
        canonical = SYNONYMS.get(token) or SYNONYMS.get(singular) or singular
        cleaned.append(canonical)
    return cleaned


def _build_idf(corpus_tokens: list[list[str]]) -> dict[str, float]:
    """Compute Inverse Document Frequency (IDF) across all item descriptions."""
    doc_count = len(corpus_tokens)
    df: Counter[str] = Counter()
    for tokens in corpus_tokens:
        for unique_tok in set(tokens):
            df[unique_tok] += 1
    return {
        term: math.log((doc_count + 1) / (freq + 1)) + 1.0
        for term, freq in df.items()
    }


def _tfidf_vector(tokens: list[str], idf: dict[str, float]) -> dict[str, float]:
    """Build a normalized TF-IDF vector for a token list."""
    if not tokens:
        return {}
    counts = Counter(tokens)
    total = len(tokens)
    vec = {}
    for term, count in counts.items():
        tf = count / total
        vec[term] = tf * idf.get(term, 1.0)
    return vec


def _cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    """Compute cosine similarity between two sparse vectors (0.0 to 1.0)."""
    if not vec_a or not vec_b:
        return 0.0
    common = set(vec_a.keys()) & set(vec_b.keys())
    dot = sum(vec_a[k] * vec_b[k] for k in common)
    norm_a = math.sqrt(sum(v * v for v in vec_a.values()))
    norm_b = math.sqrt(sum(v * v for v in vec_b.values()))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return max(0.0, min(1.0, dot / (norm_a * norm_b)))


def _location_similarity(loc_a: str, loc_b: str) -> float:
    """Compare two campus locations by keyword overlap, containment, and fuzzy matching."""
    a_clean = (loc_a or "").strip().lower()
    b_clean = (loc_b or "").strip().lower()
    tokens_a = set(tokenize(a_clean))
    tokens_b = set(tokenize(b_clean))
    if not tokens_a or not tokens_b:
        return 0.0
    if a_clean in b_clean or b_clean in a_clean or tokens_a <= tokens_b or tokens_b <= tokens_a:
        return 0.90
    jaccard = len(tokens_a & tokens_b) / len(tokens_a | tokens_b)
    seq = SequenceMatcher(None, a_clean, b_clean).ratio()
    return max(jaccard, seq * 0.85)


def _date_similarity(lost_date_str: str, found_date_str: str) -> tuple[float, str]:
    """
    Compare lost and found dates.
    A found item reported on the same day or shortly after the lost date scores highest.
    """
    try:
        lost_dt = datetime.strptime(lost_date_str, "%Y-%m-%d").date()
        found_dt = datetime.strptime(found_date_str, "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return 0.4, "Dates not comparable"

    diff = (found_dt - lost_dt).days
    abs_diff = abs(diff)

    if diff == 0:
        return 1.0, "Same day"
    if 0 < diff <= 3:
        return 0.95, f"Found {diff} day(s) after lost"
    if 3 < diff <= 7:
        return 0.80, f"Found {diff} days after lost"
    if -2 <= diff < 0:
        return 0.75, f"{abs_diff} day(s) apart"
    if abs_diff <= 14:
        return 0.50, f"{abs_diff} days apart"
    if abs_diff <= 30:
        return 0.25, f"{abs_diff} days apart"
    return 0.05, f"{abs_diff} days apart"


def _quantized_rgb_histogram(image_path: str, bins_per_channel: int = 8) -> list[int]:
    """Bucket a 256-level RGB histogram into coarse color bins so slight lighting differences still match."""
    with Image.open(image_path) as img:
        raw_hist = img.convert("RGB").resize((64, 64)).histogram()
    bucket_size = 256 // bins_per_channel
    quantized = []
    for channel in range(3):
        offset = channel * 256
        for b in range(bins_per_channel):
            start = offset + b * bucket_size
            quantized.append(sum(raw_hist[start : start + bucket_size]))
    return quantized


def _photo_similarity(photo_a_path: str | None, photo_b_path: str | None) -> float | None:
    """
    Compare two uploaded photos using quantized 3-channel RGB color histograms.
    Returns None if Pillow is unavailable or either item has no valid photo.
    """
    if not PILLOW_AVAILABLE or not photo_a_path or not photo_b_path:
        return None
    if not (os.path.exists(photo_a_path) and os.path.exists(photo_b_path)):
        return None

    try:
        hist_a = _quantized_rgb_histogram(photo_a_path)
        hist_b = _quantized_rgb_histogram(photo_b_path)

        dot = sum(a * b for a, b in zip(hist_a, hist_b))
        norm_a = math.sqrt(sum(a * a for a in hist_a))
        norm_b = math.sqrt(sum(b * b for b in hist_b))
        if norm_a == 0 or norm_b == 0:
            return None
        return max(0.0, min(1.0, dot / (norm_a * norm_b)))
    except Exception:
        return None


def compute_pair_match(
    lost_item: dict,
    found_item: dict,
    idf: dict[str, float],
    upload_folder: str = "",
) -> dict:
    """Compute a detailed AI similarity score (0-100) between one Lost and one Found item."""
    # Weight item_name twice so matching titles carry strong signal
    lost_tokens = tokenize(f"{lost_item['item_name']} {lost_item['item_name']} {lost_item['category']} {lost_item['description']}")
    found_tokens = tokenize(f"{found_item['item_name']} {found_item['item_name']} {found_item['category']} {found_item['description']}")

    vec_lost = _tfidf_vector(lost_tokens, idf)
    vec_found = _tfidf_vector(found_tokens, idf)
    tfidf_sim = _cosine_similarity(vec_lost, vec_found)

    name_seq = SequenceMatcher(
        None,
        lost_item["item_name"].lower(),
        found_item["item_name"].lower(),
    ).ratio()
    text_score = min(1.0, (tfidf_sim * 0.78) + (name_seq * 0.22))

    category_score = 1.0 if lost_item["category"] == found_item["category"] else 0.15
    location_score = _location_similarity(lost_item["location"], found_item["location"])
    date_score, date_note = _date_similarity(lost_item["event_date"], found_item["event_date"])

    photo_a = (
        os.path.join(upload_folder, lost_item["photo_filename"])
        if upload_folder and lost_item.get("photo_filename")
        else None
    )
    photo_b = (
        os.path.join(upload_folder, found_item["photo_filename"])
        if upload_folder and found_item.get("photo_filename")
        else None
    )
    photo_score = _photo_similarity(photo_a, photo_b)

    if photo_score is not None:
        total = (
            text_score * 0.52
            + location_score * 0.18
            + date_score * 0.10
            + category_score * 0.05
            + photo_score * 0.15
        )
    else:
        total = (
            text_score * 0.62
            + location_score * 0.20
            + date_score * 0.12
            + category_score * 0.06
        )

    score_pct = int(round(max(0.0, min(1.0, total)) * 100))

    shared_keywords = sorted(set(lost_tokens) & set(found_tokens))
    reasons = []
    if shared_keywords:
        reasons.append("Shared clues: " + ", ".join(shared_keywords[:5]))
    if lost_item["category"] == found_item["category"]:
        reasons.append(f"Same category ({lost_item['category']})")
    if location_score >= 0.45:
        reasons.append("Matching campus area")
    if date_score >= 0.75:
        reasons.append(date_note)
    if photo_score is not None and photo_score >= 0.70:
        reasons.append(f"Similar photo colors ({int(round(photo_score * 100))}%)")

    if score_pct >= 70:
        confidence = "High"
    elif score_pct >= 45:
        confidence = "Medium"
    else:
        confidence = "Low"

    return {
        "lost_item": lost_item,
        "found_item": found_item,
        "score": score_pct,
        "confidence": confidence,
        "breakdown": {
            "text": int(round(text_score * 100)),
            "location": int(round(location_score * 100)),
            "date": int(round(date_score * 100)),
            "photo": int(round(photo_score * 100)) if photo_score is not None else None,
        },
        "reasons": reasons or ["Partial metadata similarity"],
    }


def find_all_matches(
    items: list[dict],
    upload_folder: str = "",
    min_score: int = 25,
) -> list[dict]:
    """
    Compare all active (non-returned) Lost items against all active Found items
    and return candidate matches sorted from highest similarity score to lowest.
    """
    active_items = [item for item in items if item["status"] != "returned"]
    lost_items = [item for item in active_items if item["report_type"] == "lost"]
    found_items = [item for item in active_items if item["report_type"] == "found"]

    if not lost_items or not found_items:
        return []

    corpus_tokens = [
        tokenize(f"{i['item_name']} {i['item_name']} {i['category']} {i['description']}")
        for i in active_items
    ]
    idf = _build_idf(corpus_tokens)

    matches = []
    for lost in lost_items:
        for found in found_items:
            result = compute_pair_match(lost, found, idf, upload_folder=upload_folder)
            if result["score"] >= min_score:
                matches.append(result)

    matches.sort(key=lambda m: m["score"], reverse=True)
    return matches


def find_matches_for_item(
    target_item: dict,
    all_items: list[dict],
    upload_folder: str = "",
    min_score: int = 20,
    limit: int = 5,
) -> list[dict]:
    """Find top matching opposite-type items for a single Lost or Found item."""
    if target_item["status"] == "returned":
        return []

    opposite_type = "found" if target_item["report_type"] == "lost" else "lost"
    candidates = [
        item
        for item in all_items
        if item["report_type"] == opposite_type
        and item["status"] != "returned"
        and item["id"] != target_item["id"]
    ]
    if not candidates:
        return []

    corpus_items = [target_item] + candidates
    corpus_tokens = [
        tokenize(f"{i['item_name']} {i['item_name']} {i['category']} {i['description']}")
        for i in corpus_items
    ]
    idf = _build_idf(corpus_tokens)

    results = []
    for candidate in candidates:
        if target_item["report_type"] == "lost":
            match = compute_pair_match(target_item, candidate, idf, upload_folder=upload_folder)
            match["other_item"] = candidate
        else:
            match = compute_pair_match(candidate, target_item, idf, upload_folder=upload_folder)
            match["other_item"] = candidate

        if match["score"] >= min_score:
            results.append(match)

    results.sort(key=lambda m: m["score"], reverse=True)
    return results[:limit]


def score_verification_answer(
    verification_clue: str,
    description: str,
    claimant_answer: str,
) -> int:
    """
    Score how closely a claimant's verification answer matches the item's
    hidden verification clue (and fallback description) from 0 to 100.
    """
    answer_tokens = set(tokenize(claimant_answer))
    if not answer_tokens:
        return 0

    reference_text = verification_clue.strip() if verification_clue and verification_clue.strip() else description
    ref_tokens = set(tokenize(reference_text))
    if not ref_tokens:
        return 50

    overlap = len(answer_tokens & ref_tokens) / max(1, min(len(answer_tokens), len(ref_tokens)))
    seq = SequenceMatcher(None, reference_text.lower(), claimant_answer.lower()).ratio()
    score = (overlap * 0.72) + (seq * 0.28)
    return int(round(max(0.0, min(1.0, score)) * 100))
