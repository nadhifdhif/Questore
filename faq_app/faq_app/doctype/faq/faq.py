import frappe
from frappe.model.document import Document

from faq_app.faq_app.text import clean_multiline, clean_text, markup_problem, question_key


class FAQ(Document):
	def validate(self):
		self.question = clean_text(self.question)
		self.answer = clean_multiline(self.answer)

		if self.question and not question_key(self.question):
			frappe.throw("Pertanyaan harus berisi huruf atau angka.")

		problem = markup_problem(self.question) or markup_problem(self.answer)
		if problem:
			frappe.throw(frappe.utils.escape_html(problem), title="Teks tidak bisa disimpan")

		self.validate_duplicate()

	def validate_duplicate(self):
		if not (self.is_new() or self.has_value_changed("question") or self.has_value_changed("product")):
			return
		key = question_key(self.question)
		for other in frappe.get_all("FAQ", {"product": self.product}, ["name", "question"]):
			if other.name != self.name and question_key(other.question) == key:
				link = frappe.utils.get_link_to_form("FAQ", other.name)
				frappe.throw(f"Pertanyaan ini sudah ada untuk {self.product}: {link}", title="FAQ ganda")
