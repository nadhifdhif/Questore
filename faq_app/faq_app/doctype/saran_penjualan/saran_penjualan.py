import frappe
from frappe.model.document import Document


class SaranPenjualan(Document):
	def validate(self):
		if self.product == self.target_product:
			frappe.throw("Produk yang ditawarkan tidak boleh sama dengan produk asal.")

		other = frappe.db.exists(
			"Saran Penjualan",
			{
				"product": self.product,
				"target_product": self.target_product,
				"suggestion_type": self.suggestion_type,
				"name": ["!=", self.name],
			},
		)
		if other:
			link = frappe.utils.get_link_to_form("Saran Penjualan", other)
			frappe.throw(f"Saran ini sudah ada: {link}", title="Saran ganda")
