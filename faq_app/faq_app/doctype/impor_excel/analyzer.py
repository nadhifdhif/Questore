"""Logika murni impor: mengenali kolom dan menentukan nasib tiap baris. Tidak menyentuh database.

Satu baris Excel bisa memuat tiga hal sekaligus: produk (SKU + NAME), FAQ (QUESTION + ANSWER),
dan saran penjualan (CROSS / UP). SKU yang sama boleh berulang di banyak baris.
"""

import re
from dataclasses import dataclass, field

from faq_app.faq_app.doctype.produk.produk import SKU, clean_sku, sku_problem
from faq_app.faq_app.text import answer_key, clean_multiline, clean_text, markup_problem, question_key

from .reader import SpreadsheetError

MAX_ROWS = 5000
HEADER_SEARCH_ROWS = 20
NAME_MAX = 300
QUESTION_MAX = 500

HEADERS = {
	"sku": {"sku", "kode", "kodesku", "kodebarang", "kodeproduk", "kodeitem"},
	"name": {"name", "nama", "namabarang", "namaproduk", "namaitem", "productname", "itemname"},
	"question": {"question", "pertanyaan", "tanya"},
	"answer": {"answer", "jawaban", "jawab"},
	"cross": {"cross", "crossselling", "crosssell"},
	"up": {"up", "upselling", "upsell"},
	"suggest_name": {"suggestname", "namasaran", "namaproduksaran"},
}
SUGGESTION_TYPES = {"cross": "Cross Selling", "up": "Upselling"}
SKU_IN_TEXT = re.compile(rf"(?<![A-Z0-9]){SKU}(?![A-Z0-9])")

NEW, SAME, CHANGED = "new", "same", "changed"


@dataclass
class Existing:
	"""Isi database yang relevan dengan berkas."""

	products: dict[str, str] = field(default_factory=dict)  # sku -> nama
	faqs: dict[str, list[dict]] = field(default_factory=dict)  # sku -> [{name, question, answer}]
	suggestions: set[tuple[str, str, str]] = field(default_factory=set)  # (sku, target, jenis)


@dataclass
class Plan:
	products: dict[str, dict] = field(default_factory=dict)  # sku -> {name, status, line}
	faqs: list[dict] = field(default_factory=list)
	suggestions: list[dict] = field(default_factory=list)
	issues: list[dict] = field(default_factory=list)
	ignored_columns: list[str] = field(default_factory=list)
	total_rows: int = 0

	def problem(self, line, sku, message):
		"""Data di baris ini TIDAK diimpor dan perlu diperbaiki."""
		self.issues.append({"level": "problem", "line": line, "sku": sku, "message": message})

	def note(self, line, sku, message):
		"""Sekadar informasi; sisa isi baris tetap diimpor."""
		self.issues.append({"level": "note", "line": line, "sku": sku, "message": message})

	def count(self, kind: str) -> dict[str, int]:
		items = getattr(self, kind)
		items = items.values() if isinstance(items, dict) else items
		counts = {NEW: 0, SAME: 0, CHANGED: 0}
		for item in items:
			counts[item["status"]] += 1
		return counts


def parse(rows: list[tuple[int, list[str]]]) -> tuple[list[dict], list[str]]:
	"""Baris mentah -> rekaman per baris, ditambah daftar judul kolom yang tidak dikenal."""
	columns, header_line, ignored = _detect_columns(rows)

	records = []
	for line, cells in rows:
		if line <= header_line:
			continue
		raw = {key: cells[i] if i < len(cells) else "" for key, i in columns.items()}
		records.append(
			{
				"line": line,
				"sku": clean_sku(raw["sku"]),
				"name": clean_text(raw.get("name")),
				"question": clean_text(raw.get("question")),
				"answer": clean_multiline(raw.get("answer")),
				"cross": clean_text(raw.get("cross")),
				"up": clean_text(raw.get("up")),
				"suggest_name": clean_text(raw.get("suggest_name")),
			}
		)

	records = [r for r in records if any(value for key, value in r.items() if key != "line")]
	if not records:
		raise SpreadsheetError("Berkas ini hanya berisi judul kolom, belum ada datanya.")
	if len(records) > MAX_ROWS:
		raise SpreadsheetError(
			f"Berkas berisi {len(records)} baris; batasnya {MAX_ROWS} per impor. Bagi menjadi beberapa berkas."
		)
	return records, ignored


def _detect_columns(rows):
	for line, cells in rows[:HEADER_SEARCH_ROWS]:
		columns, ignored = {}, []
		for i, cell in enumerate(cells):
			title = re.sub(r"[^a-z0-9]", "", clean_text(cell).lower())
			key = next((k for k, titles in HEADERS.items() if title in titles and k not in columns), None)
			if key:
				columns[key] = i
			elif title:
				ignored.append(clean_text(cell)[:40])

		if "sku" not in columns or len(columns) < 2:
			continue
		if ("question" in columns) != ("answer" in columns):
			missing = "ANSWER (jawaban)" if "question" in columns else "QUESTION (pertanyaan)"
			raise SpreadsheetError(f"Kolom {missing} tidak ditemukan. QUESTION dan ANSWER harus ada keduanya.")
		return columns, line, ignored

	seen = ", ".join(f'"{clean_text(c)[:30]}"' for c in rows[0][1] if clean_text(c)) if rows else ""
	raise SpreadsheetError(
		"Judul kolom tidak dikenali. Dibutuhkan SKU dan minimal salah satu dari: NAME, QUESTION + ANSWER, CROSS, UP."
		+ (f" Judul yang terbaca: {seen}." if seen else " Berkas kosong.")
	)


def referenced_skus(records: list[dict]) -> set[str]:
	skus = {r["sku"] for r in records if r["sku"]}
	for record in records:
		for column in SUGGESTION_TYPES:
			skus.update(_targets(record[column]))
	return skus


def analyze(records: list[dict], existing: Existing, prefixes: set[str], update_existing: bool = False) -> Plan:
	plan = Plan(total_rows=len(records))

	valid = []
	for record in records:
		problem = sku_problem(record["sku"], prefixes)
		if problem:
			plan.problem(record["line"], record["sku"], problem)
		else:
			valid.append(record)

	blocked = _plan_products(plan, valid, existing, prefixes, update_existing)
	valid = [r for r in valid if r["sku"] not in blocked]
	_plan_faqs(plan, valid, existing, update_existing)
	_plan_suggestions(plan, valid, existing)

	plan.issues.sort(key=lambda issue: (issue["level"] != "problem", issue["line"]))
	return plan


# ---------------------------------------------------------------- produk


def _plan_products(plan, records, existing, prefixes, update_existing) -> set[str]:
	names: dict[str, dict[str, int]] = {}  # sku -> {nama: baris pertama}
	first_line: dict[str, int] = {}
	for record in records:
		first_line.setdefault(record["sku"], record["line"])
		found = names.setdefault(record["sku"], {})
		if record["name"]:
			found.setdefault(record["name"], record["line"])

	blocked = set()
	for sku, found in names.items():
		line = first_line[sku]
		if len(found) > 1:
			lines = ", ".join(str(n) for n in list(found.values())[:5])
			plan.problem(line, sku, f"SKU ini punya nama berbeda-beda (baris {lines}). Samakan dulu namanya.")
			blocked.add(sku)
			continue
		name = next(iter(found), "")
		problem = _name_problem(name)
		if problem:
			plan.problem(line, sku, problem)
			blocked.add(sku)
			continue
		_add_product(plan, sku, name, line, existing, update_existing)

	# SUGGEST NAME memberi nama untuk produk di kolom CROSS/UP yang belum punya baris sendiri.
	for record in records:
		targets = [t for column in SUGGESTION_TYPES for t in _targets(record[column])]
		name = record["suggest_name"]
		if len(targets) != 1 or not name or _name_problem(name):
			continue
		sku = targets[0]
		if sku in blocked or sku_problem(sku, prefixes):
			continue
		stored, planned = existing.products.get(sku), plan.products.get(sku)
		if planned is None and stored is None:
			plan.products[sku] = {"name": name, "status": NEW, "line": record["line"]}
		elif (planned or {}).get("name", stored) == sku and name != sku:
			status = NEW if stored is None else CHANGED
			plan.products[sku] = {"name": name, "status": status, "line": record["line"]}

	for sku, product in plan.products.items():
		if product["name"] == sku and product["status"] == NEW:
			plan.note(product["line"], sku, "Nama produk kosong. SKU dipakai sebagai nama sementara, lengkapi nanti.")
	return blocked


def _name_problem(name) -> str | None:
	if len(name) > NAME_MAX:
		return f"Nama produk lebih dari {NAME_MAX} karakter."
	return markup_problem(name)


def _add_product(plan, sku, name, line, existing, update_existing):
	stored = existing.products.get(sku)
	if stored is None:
		product = {"name": name or sku, "status": NEW}
	elif not name or name == stored:
		product = {"name": stored, "status": SAME}
	elif stored == sku or update_existing:  # nama sementara selalu boleh dilengkapi
		product = {"name": name, "status": CHANGED}
	else:
		product = {"name": stored, "status": SAME}
		plan.note(line, sku, f'Nama di berkas berbeda dan tidak ditimpa. Tersimpan: "{stored}". Di berkas: "{name}".')
	plan.products[sku] = {**product, "line": line}


# ------------------------------------------------------------------- FAQ


def _plan_faqs(plan, records, existing, update_existing):
	groups: dict[tuple[str, str], list[dict]] = {}
	for record in records:
		question, answer = record["question"], record["answer"]
		if not question and not answer:
			continue
		problem = _faq_problem(question, answer)
		if problem:
			plan.problem(record["line"], record["sku"], problem)
			continue
		groups.setdefault((record["sku"], question_key(question)), []).append(record)

	for (sku, key), group in groups.items():
		if len({answer_key(r["answer"]) for r in group}) > 1:
			lines = ", ".join(str(r["line"]) for r in group[:5])
			for record in group:
				message = f'Pertanyaan "{record["question"][:80]}" muncul di baris {lines} dengan jawaban berbeda.'
				plan.problem(record["line"], sku, message)
			continue

		record = group[0]
		for duplicate in group[1:]:
			plan.note(duplicate["line"], sku, f"FAQ sama persis dengan baris {record['line']}, cukup disimpan sekali.")

		faq = {"line": record["line"], "sku": sku, "question": record["question"], "answer": record["answer"]}
		stored = [f for f in existing.faqs.get(sku, []) if question_key(f["question"]) == key]
		if not stored:
			plan.faqs.append({**faq, "status": NEW})
		elif any(answer_key(f["answer"]) == answer_key(record["answer"]) for f in stored):
			plan.faqs.append({**faq, "status": SAME})
		elif update_existing:
			plan.faqs.append({**faq, "status": CHANGED, "existing": stored[0]["name"]})
		else:
			plan.faqs.append({**faq, "status": SAME})
			message = f'Jawaban untuk "{record["question"][:80]}" berbeda dari yang tersimpan dan tidak ditimpa.'
			plan.note(record["line"], sku, message)


def _faq_problem(question, answer) -> str | None:
	if not answer:
		return f'Jawaban kosong untuk pertanyaan "{question[:80]}".'
	if not question:
		return "Pertanyaan kosong, padahal jawabannya ada."
	if not question_key(question):
		return "Pertanyaan tidak berisi huruf atau angka."
	if len(question) > QUESTION_MAX:
		return f"Pertanyaan lebih dari {QUESTION_MAX} karakter."
	return markup_problem(question) or markup_problem(answer)


# ------------------------------------------------------- saran penjualan


def _targets(cell: str) -> list[str]:
	"""Satu sel boleh berisi beberapa SKU: "MDL-0003, MDL-0002" atau "MET-0037 DAN MET-0038"."""
	return list(dict.fromkeys(SKU_IN_TEXT.findall((cell or "").upper())))


def _plan_suggestions(plan, records, existing):
	seen = set()
	for record in records:
		line, sku = record["line"], record["sku"]
		for column, suggestion_type in SUGGESTION_TYPES.items():
			cell = record[column]
			if not cell:
				continue
			targets = _targets(cell)
			if not targets:
				plan.note(line, sku, f'Kolom {column.upper()} berisi "{cell[:60]}", bukan SKU. Saran dilewati.')
			for target in targets:
				key = (sku, target, suggestion_type)
				if target == sku:
					plan.note(line, sku, f"Kolom {column.upper()} menunjuk ke produk itu sendiri. Saran dilewati.")
				elif target not in plan.products and target not in existing.products:
					plan.note(line, sku, f"Produk {target} di kolom {column.upper()} belum terdaftar. Saran dilewati.")
				elif key not in seen:
					seen.add(key)
					status = SAME if key in existing.suggestions else NEW
					plan.suggestions.append(
						{"line": line, "sku": sku, "target": target, "type": suggestion_type, "status": status}
					)
