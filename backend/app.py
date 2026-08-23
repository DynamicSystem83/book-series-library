import json
import os
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

from flask import Flask, Response, jsonify, request, send_from_directory
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()


def create_app():
    app = Flask(__name__, static_folder="../frontend/dist", static_url_path="")
    CORS(app)

    database_url = os.environ.get("DATABASE_URL", "sqlite:///book_series.db")
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql://", 1)

    app.config["SQLALCHEMY_DATABASE_URI"] = database_url
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    db.init_app(app)

    with app.app_context():
        db.create_all()

    register_routes(app)
    return app


class Series(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(255), nullable=False)
    authors_json = db.Column(db.Text, default="[]")
    user_rating = db.Column(db.Float)
    api_enabled = db.Column(db.Boolean, default=False, nullable=False)
    api_query = db.Column(db.String(255))
    manual_book_count = db.Column(db.Integer, default=0, nullable=False)
    manual_owned_count = db.Column(db.Integer, default=0, nullable=False)
    manual_read_count = db.Column(db.Integer, default=0, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    books = db.relationship(
        "Book",
        backref="series",
        cascade="all, delete-orphan",
        order_by="Book.position",
    )

    @property
    def authors(self):
        try:
            return json.loads(self.authors_json or "[]")
        except json.JSONDecodeError:
            return []

    @authors.setter
    def authors(self, value):
        self.authors_json = json.dumps(value or [])

    def to_dict(self, include_books=True):
        owned_count = sum(1 for book in self.books if book.owned) if self.api_enabled else self.manual_owned_count
        read_count = sum(1 for book in self.books if book.read) if self.api_enabled else self.manual_read_count
        book_count = len(self.books) if self.api_enabled else self.manual_book_count

        payload = {
            "id": self.id,
            "title": self.title,
            "authors": self.authors,
            "userRating": self.user_rating,
            "apiEnabled": self.api_enabled,
            "apiQuery": self.api_query,
            "bookCount": book_count,
            "ownedCount": owned_count,
            "readCount": read_count,
            "createdAt": self.created_at.isoformat() if self.created_at else None,
            "updatedAt": self.updated_at.isoformat() if self.updated_at else None,
        }

        if include_books and self.api_enabled:
            payload["books"] = [book.to_dict() for book in self.books]
        else:
            payload["books"] = []
        return payload


class Book(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    series_id = db.Column(db.Integer, db.ForeignKey("series.id"), nullable=False)
    google_id = db.Column(db.String(80))
    title = db.Column(db.String(500), nullable=False)
    authors_json = db.Column(db.Text, default="[]")
    published_date = db.Column(db.String(40))
    position = db.Column(db.Integer, default=0, nullable=False)
    owned = db.Column(db.Boolean, default=False, nullable=False)
    read = db.Column(db.Boolean, default=False, nullable=False)

    @property
    def authors(self):
        try:
            return json.loads(self.authors_json or "[]")
        except json.JSONDecodeError:
            return []

    @authors.setter
    def authors(self, value):
        self.authors_json = json.dumps(value or [])

    def to_dict(self):
        return {
            "id": self.id,
            "googleId": self.google_id,
            "title": self.title,
            "authors": self.authors,
            "publishedDate": self.published_date,
            "position": self.position,
            "owned": self.owned,
            "read": self.read,
        }


def register_routes(app):
    @app.get("/api/health")
    def health():
        return {"status": "ok"}

    @app.get("/api/lookup")
    def lookup_series():
        title = (request.args.get("title") or "").strip()
        if not title:
            return jsonify({"error": "title is required"}), 400
        return jsonify(fetch_series_from_google_books(title))

    @app.get("/api/series")
    def list_series():
        rows = Series.query.order_by(Series.title.asc()).all()
        return jsonify([row.to_dict() for row in rows])

    @app.post("/api/series")
    def create_series():
        data = request.get_json(force=True)
        title = (data.get("title") or "").strip()
        if not title:
            return jsonify({"error": "title is required"}), 400

        api_enabled = bool(data.get("apiEnabled"))
        series = Series(title=title, api_enabled=api_enabled, api_query=data.get("apiQuery") or title)
        apply_series_payload(series, data, allow_books=not api_enabled)

        if api_enabled:
            lookup = data.get("lookup") or fetch_series_from_google_books(series.api_query or title)
            apply_lookup_to_series(series, lookup)

        db.session.add(series)
        db.session.commit()
        return jsonify(series.to_dict()), 201

    @app.put("/api/series/<int:series_id>")
    def update_series(series_id):
        series = Series.query.get_or_404(series_id)
        data = request.get_json(force=True)
        apply_series_payload(series, data, allow_books=series.api_enabled)
        db.session.commit()
        return jsonify(series.to_dict())

    @app.delete("/api/series/<int:series_id>")
    def delete_series(series_id):
        series = Series.query.get_or_404(series_id)
        db.session.delete(series)
        db.session.commit()
        return "", 204

    @app.post("/api/series/<int:series_id>/refresh")
    def refresh_series(series_id):
        series = Series.query.get_or_404(series_id)
        if not series.api_enabled:
            return jsonify({"error": "manual entries cannot be refreshed from the API"}), 400
        lookup = fetch_series_from_google_books(series.api_query or series.title)
        preserve = {book.google_id or book.title.lower(): (book.owned, book.read) for book in series.books}
        apply_lookup_to_series(series, lookup, preserve=preserve)
        db.session.commit()
        return jsonify(series.to_dict())

    @app.post("/api/series/refresh")
    def refresh_all_series():
        refreshed = []
        for series in Series.query.filter_by(api_enabled=True).all():
            lookup = fetch_series_from_google_books(series.api_query or series.title)
            preserve = {book.google_id or book.title.lower(): (book.owned, book.read) for book in series.books}
            apply_lookup_to_series(series, lookup, preserve=preserve)
            refreshed.append(series)
        db.session.commit()
        return jsonify([series.to_dict() for series in refreshed])

    @app.get("/api/export.xml")
    def export_xml():
        root = ET.Element("bookSeriesLibrary", exportedAt=datetime.now(timezone.utc).isoformat())
        for series in Series.query.order_by(Series.title.asc()).all():
            series_el = ET.SubElement(
                root,
                "series",
                {
                    "title": series.title,
                    "apiEnabled": str(series.api_enabled).lower(),
                    "apiQuery": series.api_query or "",
                    "userRating": "" if series.user_rating is None else str(series.user_rating),
                    "manualBookCount": str(series.manual_book_count),
                    "manualOwnedCount": str(series.manual_owned_count),
                    "manualReadCount": str(series.manual_read_count),
                },
            )
            authors_el = ET.SubElement(series_el, "authors")
            for author in series.authors:
                ET.SubElement(authors_el, "author").text = author
            books_el = ET.SubElement(series_el, "books")
            for book in series.books:
                book_el = ET.SubElement(
                    books_el,
                    "book",
                    {
                        "googleId": book.google_id or "",
                        "publishedDate": book.published_date or "",
                        "position": str(book.position),
                        "owned": str(book.owned).lower(),
                        "read": str(book.read).lower(),
                    },
                )
                ET.SubElement(book_el, "title").text = book.title
                book_authors_el = ET.SubElement(book_el, "authors")
                for author in book.authors:
                    ET.SubElement(book_authors_el, "author").text = author

        xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
        return Response(
            xml_bytes,
            mimetype="application/xml",
            headers={"Content-Disposition": "attachment; filename=book-series-library.xml"},
        )

    @app.post("/api/import")
    def import_xml():
        xml_text = request.files["file"].read() if "file" in request.files else request.data
        if not xml_text:
            return jsonify({"error": "XML file or body is required"}), 400
        imported = import_series_xml(xml_text)
        db.session.commit()
        return jsonify({"imported": imported})

    @app.route("/", defaults={"path": ""})
    @app.route("/<path:path>")
    def serve_react(path):
        static_folder = app.static_folder
        if path and os.path.exists(os.path.join(static_folder, path)):
            return send_from_directory(static_folder, path)
        return send_from_directory(static_folder, "index.html")


def apply_series_payload(series, data, allow_books):
    if "title" in data:
        series.title = (data.get("title") or series.title).strip()
    if "authors" in data:
        series.authors = clean_authors(data.get("authors"))
    if "userRating" in data:
        series.user_rating = parse_float(data.get("userRating"))
    if "apiQuery" in data:
        series.api_query = (data.get("apiQuery") or series.title).strip()

    if not series.api_enabled:
        series.manual_book_count = parse_int(data.get("bookCount"), series.manual_book_count)
        series.manual_owned_count = parse_int(data.get("ownedCount"), series.manual_owned_count)
        series.manual_read_count = parse_int(data.get("readCount"), series.manual_read_count)
        series.manual_owned_count = min(series.manual_owned_count, series.manual_book_count)
        series.manual_read_count = min(series.manual_read_count, series.manual_book_count)

    if allow_books and series.api_enabled and "books" in data:
        book_updates = {int(book["id"]): book for book in data.get("books", []) if book.get("id")}
        for book in series.books:
            update = book_updates.get(book.id)
            if update is not None:
                book.owned = bool(update.get("owned"))
                book.read = bool(update.get("read"))


def apply_lookup_to_series(series, lookup, preserve=None):
    preserve = preserve or {}
    series.title = lookup.get("title") or series.title
    series.authors = lookup.get("authors") or series.authors
    series.api_enabled = True
    series.manual_book_count = 0
    series.manual_owned_count = 0
    series.manual_read_count = 0
    series.books = []
    for index, item in enumerate(lookup.get("books", []), start=1):
        key = item.get("googleId") or item["title"].lower()
        owned, read = preserve.get(key, (False, False))
        book = Book(
            google_id=item.get("googleId"),
            title=item["title"],
            published_date=item.get("publishedDate"),
            position=index,
            owned=owned,
            read=read,
        )
        book.authors = item.get("authors", [])
        series.books.append(book)


def fetch_series_from_google_books(title):
    query = f'intitle:"{title}"'
    params = urllib.parse.urlencode(
        {"q": query, "printType": "books", "orderBy": "relevance", "maxResults": 40}
    )
    url = f"https://www.googleapis.com/books/v1/volumes?{params}"
    request_obj = urllib.request.Request(url, headers={"User-Agent": "BookSeriesLibrary/1.0"})

    try:
        with urllib.request.urlopen(request_obj, timeout=8) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except Exception as error:
        return {
            "title": title,
            "authors": [],
            "apiEnabled": False,
            "books": [],
            "sourceError": str(error),
        }

    books = []
    seen = set()
    expected = normalize_title(title)
    for item in payload.get("items", []):
        volume = item.get("volumeInfo", {})
        book_title = volume.get("title")
        if not book_title:
            continue
        normalized = normalize_title(book_title)
        if expected and expected not in normalized:
            continue
        key = item.get("id") or normalized
        if key in seen:
            continue
        seen.add(key)
        books.append(
            {
                "googleId": item.get("id"),
                "title": book_title,
                "authors": clean_authors(volume.get("authors")),
                "publishedDate": volume.get("publishedDate"),
            }
        )

    books.sort(key=lambda book: normalize_date(book.get("publishedDate")))
    return {
        "title": title,
        "authors": most_common_authors(books),
        "apiEnabled": bool(books),
        "books": books,
    }


def import_series_xml(xml_text):
    root = ET.fromstring(xml_text)
    imported = 0
    for series_el in root.findall("series"):
        title = (series_el.get("title") or "").strip()
        if not title:
            continue
        series = Series(
            title=title,
            api_enabled=series_el.get("apiEnabled", "false") == "true",
            api_query=series_el.get("apiQuery") or title,
            user_rating=parse_float(series_el.get("userRating")),
            manual_book_count=parse_int(series_el.get("manualBookCount"), 0),
            manual_owned_count=parse_int(series_el.get("manualOwnedCount"), 0),
            manual_read_count=parse_int(series_el.get("manualReadCount"), 0),
        )
        series.authors = [author.text for author in series_el.findall("./authors/author") if author.text]
        for index, book_el in enumerate(series_el.findall("./books/book"), start=1):
            book = Book(
                google_id=book_el.get("googleId") or None,
                title=book_el.findtext("title") or "Untitled",
                published_date=book_el.get("publishedDate") or None,
                position=parse_int(book_el.get("position"), index),
                owned=book_el.get("owned", "false") == "true",
                read=book_el.get("read", "false") == "true",
            )
            book.authors = [author.text for author in book_el.findall("./authors/author") if author.text]
            series.books.append(book)
        db.session.add(series)
        imported += 1
    return imported


def clean_authors(value):
    if isinstance(value, str):
        value = [piece.strip() for piece in value.split(",")]
    return [str(author).strip() for author in (value or []) if str(author).strip()]


def most_common_authors(books):
    counts = {}
    for book in books:
        for author in book.get("authors", []):
            counts[author] = counts.get(author, 0) + 1
    return [author for author, _ in sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:4]]


def normalize_title(value):
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def normalize_date(value):
    match = re.match(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", value or "")
    if not match:
        return "9999-99-99"
    year, month, day = match.groups()
    return f"{year}-{month or '01'}-{day or '01'}"


def parse_int(value, fallback=0):
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return fallback


def parse_float(value):
    if value in ("", None):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
