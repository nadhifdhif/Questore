import json

import frappe
from frappe.model.document import Document

from faq_app.faq_app.doctype.produk.produk import get_prefixes

from .analyzer import CHANGED, NEW, Existing, Plan, analyze, parse, referenced_skus
from .reader import SpreadsheetError, read_rows

READY = "Siap Disimpan"
DONE = "Selesai"


class ImporExcel(Document):
	def validate(self):
		before = self.get_doc_before_save()
		if before and before.status == DONE and not self.flags.committing:
			frappe.throw("Impor ini sudah selesai. Buat impor baru untuk berkas lain.")
		if not self.flags.committing:
			self.status = READY
			self.set_result(self.build_plan())

	@frappe.whitelist()
	def commit(self):
		"""Menulis isi berkas ke database. Gagal di tengah = tidak ada yang tersimpan (satu transaksi)."""
		self.check_permission("write")
		# Kunci baris ini supaya klik ganda tidak menjalankan impor dua kali.
		status = frappe.db.get_value(self.doctype, self.name, "status", for_update=True)
		if status != READY:
			frappe.throw("Impor ini sudah selesai atau belum disimpan. Muat ulang halaman.")

		# Pakai isi dokumen yang tersimpan, dan analisis ulang terhadap isi database saat ini.
		self.reload()
		plan = self.build_plan()
		self.write(plan)

		self.flags.committing = True
		self.status = DONE
		self.set_result(plan)
		self.save()

	def write(self, plan: Plan):
		for sku, product in plan.products.items():
			if product["status"] == NEW:
				frappe.get_doc(doctype="Produk", sku=sku, product_name=product["name"]).insert()
			elif product["status"] == CHANGED:
				doc = frappe.get_doc("Produk", sku)
				doc.product_name = product["name"]
				doc.save()

		for faq in plan.faqs:
			values = {"question": faq["question"], "answer": faq["answer"]}
			if faq["status"] == NEW:
				frappe.get_doc(doctype="FAQ", product=faq["sku"], **values).insert()
			elif faq["status"] == CHANGED:
				frappe.get_doc("FAQ", faq["existing"]).update(values).save()

		for suggestion in plan.suggestions:
			if suggestion["status"] == NEW:
				frappe.get_doc(
					doctype="Saran Penjualan",
					product=suggestion["sku"],
					target_product=suggestion["target"],
					suggestion_type=suggestion["type"],
				).insert()

	def build_plan(self) -> Plan:
		try:
			filename, content = self.read_file()
			records, ignored = parse(read_rows(filename, content))
		except SpreadsheetError as e:
			frappe.throw(frappe.utils.escape_html(str(e)), title="Berkas tidak bisa diimpor")

		existing = load_existing(referenced_skus(records))
		plan = analyze(records, existing, get_prefixes(), bool(self.update_existing))
		plan.ignored_columns = ignored
		return plan

	def read_file(self) -> tuple[str, bytes]:
		for name in frappe.get_all("File", {"file_url": self.file}, pluck="name"):
			file = frappe.get_doc("File", name)
			if file.has_permission("read") and not file.is_remote_file:
				with open(file.get_full_path(), "rb") as f:
					return file.file_url, f.read()
		raise SpreadsheetError("Berkas tidak ditemukan. Unggah ulang berkasnya.")

	def set_result(self, plan: Plan):
		counts = {kind: plan.count(kind) for kind in ("products", "faqs", "suggestions")}
		self.total_rows = plan.total_rows
		self.product_count = counts["products"][NEW]
		self.faq_count = counts["faqs"][NEW]
		self.suggestion_count = counts["suggestions"][NEW]
		self.problem_count = sum(issue["level"] == "problem" for issue in plan.issues)
		self.result = json.dumps(
			{"counts": counts, "issues": plan.issues, "ignored_columns": plan.ignored_columns}
		)


def load_existing(skus: set[str]) -> Existing:
	existing = Existing()
	if not skus:
		return existing
	skus = list(skus)
	for row in frappe.get_all("Produk", {"name": ["in", skus]}, ["name", "product_name"]):
		existing.products[row.name] = row.product_name
	for row in frappe.get_all(
		"FAQ", {"product": ["in", skus]}, ["name", "product", "question", "answer"], order_by="creation, name"
	):
		existing.faqs.setdefault(row.product, []).append(row)
	for row in frappe.get_all(
		"Saran Penjualan", {"product": ["in", skus]}, ["product", "target_product", "suggestion_type"]
	):
		existing.suggestions.add((row.product, row.target_product, row.suggestion_type))
	return existing
