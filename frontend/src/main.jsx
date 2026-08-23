import React, { useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  BookOpen,
  Check,
  ChevronDown,
  ChevronRight,
  Download,
  FileUp,
  Plus,
  RefreshCw,
  Save,
  Search,
  Star,
  Trash2,
  X,
} from "lucide-react";
import "./styles.css";

const api = {
  async listSeries() {
    return request("/api/series");
  },
  async lookup(title) {
    return request(`/api/lookup?title=${encodeURIComponent(title)}`);
  },
  async createSeries(payload) {
    return request("/api/series", { method: "POST", body: JSON.stringify(payload) });
  },
  async updateSeries(id, payload) {
    return request(`/api/series/${id}`, { method: "PUT", body: JSON.stringify(payload) });
  },
  async deleteSeries(id) {
    await fetch(`/api/series/${id}`, { method: "DELETE" });
  },
  async refreshAll() {
    return request("/api/series/refresh", { method: "POST" });
  },
  async importXml(file) {
    const form = new FormData();
    form.append("file", file);
    return request("/api/import", { method: "POST", body: form, skipJsonHeaders: true });
  },
};

async function request(path, options = {}) {
  const headers = options.skipJsonHeaders ? {} : { "Content-Type": "application/json" };
  const response = await fetch(path, { ...options, headers: { ...headers, ...(options.headers || {}) } });
  if (!response.ok) {
    const error = await response.json().catch(() => ({ error: "Request failed" }));
    throw new Error(error.error || "Request failed");
  }
  return response.json();
}

function App() {
  const [series, setSeries] = useState([]);
  const [expanded, setExpanded] = useState({});
  const [showForm, setShowForm] = useState(false);
  const [editingId, setEditingId] = useState(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  async function load() {
    setBusy(true);
    try {
      setSeries(await api.listSeries());
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    load();
  }, []);

  async function saveSeries(row) {
    const saved = await api.updateSeries(row.id, {
      userRating: row.userRating,
      bookCount: row.bookCount,
      ownedCount: row.ownedCount,
      readCount: row.readCount,
      books: row.books,
    });
    setSeries((items) => items.map((item) => (item.id === saved.id ? saved : item)));
    setEditingId(null);
    setMessage("Saved changes.");
  }

  async function refreshAll() {
    setBusy(true);
    setMessage("");
    try {
      await api.refreshAll();
      await load();
      setMessage("API-backed series were refreshed.");
    } catch (error) {
      setMessage(error.message);
    } finally {
      setBusy(false);
    }
  }

  async function removeSeries(id) {
    await api.deleteSeries(id);
    setSeries((items) => items.filter((item) => item.id !== id));
  }

  async function importXml(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    setBusy(true);
    try {
      const result = await api.importXml(file);
      await load();
      setMessage(`Imported ${result.imported} series.`);
    } catch (error) {
      setMessage(error.message);
    } finally {
      event.target.value = "";
      setBusy(false);
    }
  }

  return (
    <main className="shell">
      <header className="app-header">
        <div>
          <p className="eyebrow">Personal catalog</p>
          <h1>Book Series Library</h1>
        </div>
        <div className="toolbar">
          <button className="icon-button primary" onClick={() => setShowForm(true)} title="Add series">
            <Plus size={18} />
            <span>Add</span>
          </button>
          <button className="icon-button" onClick={refreshAll} disabled={busy} title="Refresh API entries">
            <RefreshCw size={18} />
            <span>Refresh</span>
          </button>
          <a className="icon-button" href="/api/export.xml" title="Export XML">
            <Download size={18} />
            <span>Export</span>
          </a>
          <label className="icon-button" title="Import XML">
            <FileUp size={18} />
            <span>Import</span>
            <input type="file" accept=".xml,application/xml,text/xml" onChange={importXml} />
          </label>
        </div>
      </header>

      {message && <div className="status">{message}</div>}

      <section className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Book series title</th>
              <th>Author(s)</th>
              <th>User rating</th>
              <th>Books</th>
              <th>Owned</th>
              <th>Read</th>
              <th aria-label="Actions"></th>
            </tr>
          </thead>
          <tbody>
            {series.map((row) => (
              <SeriesRow
                key={row.id}
                row={row}
                expanded={!!expanded[row.id]}
                editing={editingId === row.id}
                onToggle={() => row.apiEnabled && setExpanded((value) => ({ ...value, [row.id]: !value[row.id] }))}
                onEdit={() => setEditingId(row.id)}
                onCancel={() => setEditingId(null)}
                onSave={saveSeries}
                onDelete={removeSeries}
              />
            ))}
            {!series.length && (
              <tr>
                <td className="empty" colSpan="7">
                  {busy ? "Loading..." : "No series yet. Add one to start your catalog."}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>

      {showForm && (
        <AddSeriesDialog
          onClose={() => setShowForm(false)}
          onCreated={(created) => {
            setSeries((items) => [...items, created].sort((a, b) => a.title.localeCompare(b.title)));
            setShowForm(false);
          }}
        />
      )}
    </main>
  );
}

function SeriesRow({ row, expanded, editing, onToggle, onEdit, onCancel, onSave, onDelete }) {
  const [draft, setDraft] = useState(row);

  useEffect(() => {
    setDraft(row);
  }, [row, editing]);

  const authors = row.authors?.join(", ") || "Unknown";
  const visible = editing ? draft : row;

  function updateBook(bookId, patch) {
    setDraft((value) => ({
      ...value,
      books: value.books.map((book) => (book.id === bookId ? { ...book, ...patch } : book)),
    }));
  }

  return (
    <>
      <tr className={row.apiEnabled ? "clickable" : ""}>
        <td onClick={onToggle}>
          <div className="title-cell">
            {row.apiEnabled ? expanded ? <ChevronDown size={18} /> : <ChevronRight size={18} /> : <BookOpen size={18} />}
            <span>{row.title}</span>
          </div>
        </td>
        <td>{authors}</td>
        <td>
          {editing ? (
            <RatingInput value={draft.userRating ?? ""} onChange={(userRating) => setDraft({ ...draft, userRating })} />
          ) : (
            <Rating value={row.userRating} />
          )}
        </td>
        <td>
          {editing && !row.apiEnabled ? (
            <NumberInput value={draft.bookCount} onChange={(bookCount) => setDraft({ ...draft, bookCount })} />
          ) : (
            row.bookCount
          )}
        </td>
        <td>
          {editing && !row.apiEnabled ? (
            <NumberInput value={draft.ownedCount} onChange={(ownedCount) => setDraft({ ...draft, ownedCount })} />
          ) : (
            row.ownedCount
          )}
        </td>
        <td>
          {editing && !row.apiEnabled ? (
            <NumberInput value={draft.readCount} onChange={(readCount) => setDraft({ ...draft, readCount })} />
          ) : (
            row.readCount
          )}
        </td>
        <td>
          <div className="row-actions">
            {editing ? (
              <>
                <button className="square success" onClick={() => onSave(draft)} title="Save">
                  <Save size={16} />
                </button>
                <button className="square" onClick={onCancel} title="Cancel">
                  <X size={16} />
                </button>
              </>
            ) : (
              <>
                <button className="square" onClick={onEdit} title="Edit">
                  <Star size={16} />
                </button>
                <button className="square danger" onClick={() => onDelete(row.id)} title="Delete">
                  <Trash2 size={16} />
                </button>
              </>
            )}
          </div>
        </td>
      </tr>
      {expanded && row.apiEnabled && (
        <tr>
          <td colSpan="7" className="books-cell">
            <div className="book-list">
              {draft.books.map((book) => (
                <div className="book-item" key={book.id}>
                  <div>
                    <strong>{book.position}. {book.title}</strong>
                    <span>{book.authors?.join(", ") || "Unknown author"} {book.publishedDate ? `- ${book.publishedDate}` : ""}</span>
                  </div>
                  {editing ? (
                    <div className="checks">
                      <label><input type="checkbox" checked={book.owned} onChange={(event) => updateBook(book.id, { owned: event.target.checked })} /> Owned</label>
                      <label><input type="checkbox" checked={book.read} onChange={(event) => updateBook(book.id, { read: event.target.checked })} /> Read</label>
                    </div>
                  ) : (
                    <div className="badges">
                      <span className={book.owned ? "badge on" : "badge"}>Owned</span>
                      <span className={book.read ? "badge on" : "badge"}>Read</span>
                    </div>
                  )}
                </div>
              ))}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

function AddSeriesDialog({ onClose, onCreated }) {
  const [title, setTitle] = useState("");
  const [lookup, setLookup] = useState(null);
  const [manual, setManual] = useState(false);
  const [form, setForm] = useState({ authors: "", userRating: "", bookCount: 0, ownedCount: 0, readCount: 0 });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const foundBooks = lookup?.books?.length || 0;

  async function runLookup() {
    setBusy(true);
    setError("");
    try {
      const result = await api.lookup(title);
      setLookup(result);
      setManual(!result.books.length);
    } catch (err) {
      setLookup(null);
      setManual(true);
      setError("No API result could be loaded. Enter the series manually.");
    } finally {
      setBusy(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const payload = manual
        ? {
            title,
            apiEnabled: false,
            authors: form.authors.split(",").map((value) => value.trim()).filter(Boolean),
            userRating: form.userRating,
            bookCount: form.bookCount,
            ownedCount: form.ownedCount,
            readCount: form.readCount,
          }
        : { title, apiEnabled: true, apiQuery: title, lookup, userRating: form.userRating };
      onCreated(await api.createSeries(payload));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop">
      <form className="modal" onSubmit={submit}>
        <div className="modal-head">
          <h2>Add series</h2>
          <button type="button" className="square" onClick={onClose} title="Close"><X size={18} /></button>
        </div>

        <label>
          Series title
          <div className="search-line">
            <input value={title} onChange={(event) => setTitle(event.target.value)} required />
            <button type="button" className="icon-button" onClick={runLookup} disabled={!title || busy}>
              <Search size={18} />
              <span>Find</span>
            </button>
          </div>
        </label>

        {lookup && (
          <div className={foundBooks ? "lookup good" : "lookup"}>
            {foundBooks ? (
              <>
                <Check size={18} />
                <span>Found {foundBooks} likely books. Authors: {lookup.authors.join(", ") || "Unknown"}.</span>
              </>
            ) : (
              <span>No matching API books found.</span>
            )}
          </div>
        )}

        <label className="switch">
          <input type="checkbox" checked={manual} onChange={(event) => setManual(event.target.checked)} />
          Manual entry
        </label>

        {manual && (
          <div className="manual-grid">
            <label>Author(s)<input value={form.authors} onChange={(event) => setForm({ ...form, authors: event.target.value })} placeholder="Comma separated" /></label>
            <label>Books<input type="number" min="0" value={form.bookCount} onChange={(event) => setForm({ ...form, bookCount: event.target.value })} /></label>
            <label>Owned<input type="number" min="0" value={form.ownedCount} onChange={(event) => setForm({ ...form, ownedCount: event.target.value })} /></label>
            <label>Read<input type="number" min="0" value={form.readCount} onChange={(event) => setForm({ ...form, readCount: event.target.value })} /></label>
          </div>
        )}

        <label>
          User rating
          <RatingInput value={form.userRating} onChange={(userRating) => setForm({ ...form, userRating })} />
        </label>

        {error && <div className="error">{error}</div>}

        <div className="modal-actions">
          <button type="button" className="icon-button" onClick={onClose}>Cancel</button>
          <button className="icon-button primary" disabled={busy || !title}>
            <Plus size={18} />
            <span>Add series</span>
          </button>
        </div>
      </form>
    </div>
  );
}

function RatingInput({ value, onChange }) {
  return <input className="rating-input" type="number" min="0" max="5" step="0.1" value={value} onChange={(event) => onChange(event.target.value)} />;
}

function NumberInput({ value, onChange }) {
  return <input className="count-input" type="number" min="0" value={value ?? 0} onChange={(event) => onChange(event.target.value)} />;
}

function Rating({ value }) {
  if (value === null || value === undefined) return <span className="muted">Not rated</span>;
  return <span className="rating"><Star size={15} fill="currentColor" /> {Number(value).toFixed(1)}</span>;
}

createRoot(document.getElementById("root")).render(<App />);
