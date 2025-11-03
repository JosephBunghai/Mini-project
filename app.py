import os
import re
from datetime import datetime
from io import BytesIO

from flask import Flask, request, jsonify, render_template, send_from_directory
import mysql.connector
from mysql.connector import Error
from PIL import Image
import numpy as np
import cv2
import easyocr

# --------------------
# Configuration
# --------------------
UPLOAD_FOLDER = "uploads"
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg"}

DB_CONFIG = mysql.connector.connect(
    host="localhost",
    user="root",
    password="Joseph@47",  # use the same one from your test_db.py
    database="lpr_system"
)
cursor = DB_CONFIG.cursor(dictionary=True)
print("✅ Connected to MySQL successfully!")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# --------------------
# App & DB
# --------------------
app = Flask(__name__, static_folder="static", template_folder="templates")
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
reader = easyocr.Reader(['en'], gpu=False)  # set gpu=True if available

def get_db_connection():
    try:
        conn = mysql.connector.connect(**DB_CONFIG)
        return conn
    except Error as e:
        print("DB connection error:", e)
        return None

# --------------------
# Utility functions
# --------------------
def allowed_file(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

def save_image_file(file_storage, prefix="img"):
    """Save uploaded FileStorage to uploads folder and return saved path."""
    ext = file_storage.filename.rsplit(".", 1)[1].lower() if "." in file_storage.filename else "jpg"
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    filename = f"{prefix}_{timestamp}.{ext}"
    path = os.path.join(app.config["UPLOAD_FOLDER"], filename)
    file_storage.save(path)
    return path

def image_from_bytes(bytes_data):
    """Return numpy array (BGR) from bytes."""
    image = Image.open(BytesIO(bytes_data)).convert("RGB")
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)

def preprocess_for_ocr(img_bgr):
    """Optional preprocessing — convert to grayscale & bilateral filter to preserve edges."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    filtered = cv2.bilateralFilter(gray, 9, 75, 75)
    return filtered

def detect_plate_text(img_bgr):
    """
    Given a BGR image (numpy), run EasyOCR and try to find a plate-like string.
    Returns best_match_text (or empty) and full OCR results for debugging.
    """
    # run easyocr on the full image (it's simpler for a general demo)
    # You can add plate localization using contours or a Haar cascade for better precision.
    img_rgb = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2RGB)
    results = reader.readtext(img_rgb, detail=0)  # list of text strings

    # Clean OCR results and try to match typical Indian / common plate patterns
    ocr_candidates = []
    for txt in results:
        cleaned = re.sub(r'[^A-Z0-9]', '', txt.upper())
        if cleaned:
            ocr_candidates.append(cleaned)

    # Common pattern heuristics (India-like): 2 letters + 1-2 digits + 1-2 letters + 4 digits (e.g., MH12AB1234)
    plate_regexes = [
        re.compile(r'^[A-Z]{2}\d{1,2}[A-Z]{1,2}\d{4}$'),           # MH12AB1234
        re.compile(r'^[A-Z]{2}\d{1,2}[A-Z]{1,2}\d{3,4}$'),         # variation
        re.compile(r'^[A-Z0-9]{6,10}$')                           # generic 6-10 chars
    ]

    # First try exact regex matches
    for cand in ocr_candidates:
        for rx in plate_regexes:
            if rx.match(cand):
                return cand, results

    # If no match, return the longest OCR result cleaned
    if ocr_candidates:
        ocr_candidates.sort(key=len, reverse=True)
        return ocr_candidates[0], results

    # fallback: join results
    return ("", results)

# --------------------
# Routes
# --------------------
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/scan")
def scan_page():
    return render_template("scan.html")

@app.route("/records")
def records_page():
    return render_template("records.html")

@app.route("/detect", methods=["POST"])
def detect_route():
    """
    Accepts multipart/form-data with 'image' file.
    Returns JSON: { plate: str, ocr_results: [...], image_path: '...' (saved) }
    """
    if "image" not in request.files:
        return jsonify({"error": "No image uploaded"}), 400
    file = request.files["image"]
    if file.filename == "":
        return jsonify({"error": "No file selected"}), 400
    if not allowed_file(file.filename):
        return jsonify({"error": "File type not allowed"}), 400

    # Save temporary copy
    saved_path = save_image_file(file, prefix="detect")
    # Read back image with cv2
    img_bgr = cv2.imread(saved_path)
    if img_bgr is None:
        return jsonify({"error": "Cannot read image"}), 400

    plate_text, ocr_full = detect_plate_text(img_bgr)
    return jsonify({"plate": plate_text, "ocr": ocr_full, "image_path": saved_path})

@app.route("/register", methods=["POST"])
def register_route():
    """
    Accepts multipart/form-data:
      - 'image' file (required)
      - 'plate' (optional; backend will detect if missing)
      - 'vehicle_name','model','color'
    Saves record into MySQL and returns JSON.
    """
    # Validate image
    if "image" not in request.files:
        return jsonify({"error": "Image required"}), 400
    file = request.files["image"]
    if not allowed_file(file.filename):
        return jsonify({"error": "File type not allowed"}), 400

    # Save image
    saved_path = save_image_file(file, prefix="plate")
    img_bgr = cv2.imread(saved_path)
    if img_bgr is None:
        return jsonify({"error": "Failed to process image"}), 400

    # Detect plate if not provided
    plate = request.form.get("plate", "").strip()
    if not plate:
        plate, _ = detect_plate_text(img_bgr)
    plate = plate.strip().upper()

    vehicle_name = request.form.get("vehicle_name", "").strip()
    model = request.form.get("model", "").strip()
    color = request.form.get("color", "").strip()

    # Basic validation
    if not plate:
        return jsonify({"error": "Plate not detected and not provided"}), 400
    if not (vehicle_name and model and color):
        return jsonify({"error": "vehicle_name, model and color are required"}), 400

    conn = get_db_connection()
    if conn is None:
        return jsonify({"error": "DB connection failed"}), 500

    try:
        cur = conn.cursor(dictionary=True)
        # check existing plate
        cur.execute("SELECT id, seen_count FROM plates WHERE plate_number=%s", (plate,))
        row = cur.fetchone()
        if row:
            # update seen_count and optionally update last seen timestamp and image
            cur.execute("UPDATE plates SET seen_count = seen_count + 1, image_path=%s, created_at=%s WHERE id=%s",
                        (saved_path, datetime.now(), row["id"]))
            conn.commit()
            response = {"message": f"Duplicate plate: {plate}. Incremented seen_count.", "plate": plate}
        else:
            cur.execute(
                "INSERT INTO plates (plate_number, vehicle_name, model, color, image_path) VALUES (%s,%s,%s,%s,%s)",
                (plate, vehicle_name, model, color, saved_path)
            )
            conn.commit()
            response = {"message": f"Plate {plate} registered.", "plate": plate}
    except Exception as e:
        print("DB error:", e)
        return jsonify({"error": "DB error"}), 500
    finally:
        conn.close()

    return jsonify(response)

@app.route("/get_plates", methods=["GET"])
def get_plates():
    conn = get_db_connection()
    if conn is None:
        return jsonify({"error": "DB connection failed"}), 500
    try:
        cur = conn.cursor(dictionary=True)
        cur.execute("SELECT * FROM plates ORDER BY created_at DESC")
        rows = cur.fetchall()
        return jsonify(rows)
    except Exception as e:
        print("DB error:", e)
        return jsonify({"error": "DB error"}), 500
    finally:
        conn.close()

@app.route("/delete_plate/<int:plate_id>", methods=["DELETE"])
def delete_plate(plate_id):
    conn = get_db_connection()
    if conn is None:
        return jsonify({"error": "DB connection failed"}), 500
    try:
        cur = conn.cursor()
        # delete image file if exists
        cur.execute("SELECT image_path FROM plates WHERE id=%s", (plate_id,))
        row = cur.fetchone()
        if row:
            img_path = row[0]
            if img_path and os.path.exists(img_path):
                try:
                    os.remove(img_path)
                except Exception:
                    pass
        cur.execute("DELETE FROM plates WHERE id=%s", (plate_id,))
        conn.commit()
        return jsonify({"message": "Deleted"}), 200
    except Exception as e:
        print("DB error:", e)
        return jsonify({"error": "DB error"}), 500
    finally:
        conn.close()

# Serve uploaded images
@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)

# --------------------
# Run
# --------------------
if __name__ == "__main__":
    # Ensure uploads exists
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    app.run(debug=True, host="0.0.0.0", port=5000)
