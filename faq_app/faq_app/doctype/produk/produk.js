{% include "faq_app/faq_app/panel/produk_panel.js" %}

frappe.ui.form.on("Produk", {
	refresh(frm) {
		if (frm.is_new()) return;
		frm.produk_panel ??= new faq_app.ProdukPanel(frm.get_field("panel").$wrapper, {
			open_product: (sku) => frappe.set_route("Form", "Produk", sku),
		});
		frm.produk_panel.show(frm.doc.name);
	},
});
