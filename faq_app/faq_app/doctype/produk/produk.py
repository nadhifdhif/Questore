import re

import frappe
from frappe.model.document import Document

from faq_app.faq_app.text import clean_text

# ABC-1234, boleh diikuti akhiran varian berupa huruf: DSP-0041PK, MDL-0003SN, MDL-0010M
SKU = r"[A-Z]{3}-[0-9]{4}[A-Z]{0,4}"


def clean_sku(value) -> str:
	return clean_text(value).upper()


def get_prefixes() -> set[str]:
	"""Daftar prefix diambil dari Options field Kategori, jadi menambah prefix cukup di satu tempat."""
	options = frappe.get_meta("Produk").get_field("sku_prefix").options or ""
	return {option.strip() for option in options.split("\n") if option.strip()}


def sku_problem(sku: str, prefixes: set[str]) -> str | None:
	if not sku:
		return "SKU kosong."
	if not re.fullmatch(SKU, sku):
		return f"Format SKU harus ABC-1234 (boleh berakhiran huruf, mis. ABC-1234PK). SKU: {sku}"
	if sku[:3] not in prefixes:
		return f"Prefix SKU '{sku[:3]}' tidak dikenal. SKU: {sku}"
	return None


class Produk(Document):
	def before_naming(self):
		self.sku = clean_sku(self.sku)

	def validate(self):
		problem = sku_problem(self.sku, get_prefixes())
		if problem:
			frappe.throw(frappe.utils.escape_html(problem), title="SKU tidak valid")
		self.sku_prefix = self.sku[:3]
		self.product_name = clean_text(self.product_name)
