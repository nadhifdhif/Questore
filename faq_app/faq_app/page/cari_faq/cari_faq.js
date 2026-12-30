{% include "faq_app/faq_app/panel/search.js" %}
{% include "faq_app/faq_app/panel/produk_panel.js" %}

const PAGE = "cari-faq";

frappe.pages[PAGE].on_page_load = (wrapper) => {
	const page = frappe.ui.make_app_page({ parent: wrapper, title: "Cari FAQ", single_column: true });
	wrapper.cari_faq = new CariFaq(page);
};

// Dipanggil setiap kali alamat berubah, termasuk tombol Back dan pindah produk.
frappe.pages[PAGE].on_page_show = (wrapper) => wrapper.cari_faq.show(frappe.get_route()[1]);

class CariFaq {
	constructor(page) {
		this.products = [];
		this.options = [];
		this.active = 0;
		frappe.dom.set_style(SEARCH_CSS, "servolta-search-style");
		this.$root = $(`<div class="srv-search">
			<div class="srv-box">
				<input type="text" class="form-control" role="combobox" autocomplete="off" aria-expanded="false"
					aria-controls="srv-options" aria-label="SKU atau nama barang"
					placeholder="Ketik SKU atau nama barang, misalnya BRD-0001 atau sensor suhu">
				<ul id="srv-options" class="srv-options" role="listbox" hidden></ul>
			</div>
			<div class="srv-product"></div>
			<div class="srv-panel-slot"></div>
		</div>`).appendTo(page.main);
		this.$input = this.$root.find("input[role=combobox]");
		this.$options = this.$root.find(".srv-options");
		this.$product = this.$root.find(".srv-product");
		this.$slot = this.$root.find(".srv-panel-slot");
		this.panel = new faq_app.ProdukPanel(this.$slot, { open_product: (sku) => this.open(sku) });

		this.$input.on("input", () => this.search());
		this.$input.on("focus", () => {
			this.$input.trigger("select");
			if (!this.sku) this.search();
		});
		this.$input.on("blur", () => {
			this.close();
			this.reset_input();
		});
		this.$input.on("keydown", (e) => this.on_keydown(e));
		// mousedown, bukan click: harus jalan sebelum kotak pencarian kehilangan fokus.
		this.$options.on("mousedown", "[data-index]", (e) => {
			e.preventDefault();
			this.choose(Number(e.currentTarget.dataset.index));
		});
	}

	async show(sku) {
		this.sku = sku || "";
		this.close();
		if (!this.products.length) this.render_product("Memuat daftar produk...");
		await this.load_products();
		if (this.sku !== (sku || "")) return; // pengguna sudah pindah produk
		this.render_product();
		this.reset_input();
		if (this.sku) this.panel.show(this.sku);
		else this.$input.trigger("focus");
	}

	async load_products() {
		const rows = await frappe.xcall(
			"frappe.client.get_list",
			{ doctype: "Produk", fields: ["name", "product_name"], order_by: "name asc", limit_page_length: 0 },
			"GET"
		);
		this.products = rows.map((row) => ({ sku: row.name, name: row.product_name }));
	}

	open(sku) {
		frappe.set_route(PAGE, sku);
	}

	get product() {
		return this.products.find((p) => p.sku === this.sku);
	}

	render_product(message) {
		const { product } = this;
		this.$slot.toggle(!message && !!product);
		if (product && !message) {
			this.$product.html(`<div class="srv-head"><div>
				<span class="srv-sku">${frappe.utils.escape_html(product.sku)}</span>
				<h3>${frappe.utils.escape_html(product.name)}</h3></div>
				<a class="btn btn-default btn-sm" href="${frappe.utils.get_form_link("Produk", product.sku)}">Data produk</a></div>`);
			return;
		}
		message ??= this.sku
			? `Produk ${frappe.utils.escape_html(this.sku)} tidak ditemukan.`
			: `Ketik SKU atau nama barang di atas. ${this.products.length} produk terdaftar.`;
		this.$product.html(`<p class="srv-empty">${message}</p>`);
	}

	reset_input() {
		this.$input.val(this.product ? `${this.product.sku} - ${this.product.name}` : "");
	}

	search() {
		const query = this.$input.val();
		let results = searchProducts(this.products, query, { limit: 10 });
		let note = "";
		if (!results.length && query.trim().length >= 3) {
			results = searchProducts(this.products, query, { limit: 3, loose: true });
			if (results.length) note = "Tidak ada yang persis. Maksud Anda salah satu dari ini?";
		}
		if (!results.length) note = "Tidak ada produk yang cocok. Coba kata kunci lain.";
		this.options = results.map((r) => r.product);
		this.active = 0;
		this.render_options(note);
	}

	render_options(note = "") {
		const items = this.options.map(
			(p, i) => `<li role="option" data-index="${i}" aria-selected="${i === this.active}">
				<span class="srv-sku">${frappe.utils.escape_html(p.sku)}</span>
				<span>${frappe.utils.escape_html(p.name)}</span></li>`
		);
		this.$options.html((note ? `<li class="srv-note">${note}</li>` : "") + items.join("")).prop("hidden", false);
		this.$input.attr("aria-expanded", "true");
	}

	move(step) {
		if (this.$options.prop("hidden")) return this.search();
		if (!this.options.length) return;
		this.active = (this.active + step + this.options.length) % this.options.length;
		const $items = this.$options.find("[data-index]").attr("aria-selected", "false");
		$items.eq(this.active).attr("aria-selected", "true")[0].scrollIntoView({ block: "nearest" });
	}

	on_keydown(e) {
		if (e.key === "ArrowDown" || e.key === "ArrowUp") {
			e.preventDefault();
			this.move(e.key === "ArrowDown" ? 1 : -1);
		} else if (e.key === "Enter") {
			e.preventDefault();
			if (!this.$options.prop("hidden")) this.choose(this.active);
		} else if (e.key === "Escape") {
			this.close();
		}
	}

	choose(index) {
		const product = this.options[index];
		if (!product) return;
		this.close();
		this.$input.trigger("blur");
		this.open(product.sku);
	}

	close() {
		this.$options.prop("hidden", true);
		this.$input.attr("aria-expanded", "false");
	}
}

const SEARCH_CSS = `
.srv-search { max-width: 960px; margin: 0 auto; padding: 16px 0 40px; }
.srv-box { position: relative; margin-bottom: 18px; }
.srv-box .form-control { height: 44px; font-size: 15px; padding: 0 14px; }
.srv-options { position: absolute; z-index: 20; top: calc(100% + 4px); left: 0; right: 0; max-height: 420px; overflow: auto; list-style: none; margin: 0; padding: 6px; background: var(--card-bg); border: 1px solid var(--border-color); border-radius: var(--border-radius-md); box-shadow: var(--shadow-lg); }
.srv-options [data-index] { display: flex; gap: 10px; align-items: baseline; padding: 8px 10px; border-radius: 6px; cursor: pointer; }
.srv-options [data-index]:hover, .srv-options [aria-selected=true] { background: var(--subtle-fg); }
.srv-note { padding: 8px 10px; color: var(--text-muted); }
.srv-head { display: flex; gap: 16px; align-items: center; justify-content: space-between; border: 1px solid var(--border-color); border-radius: var(--border-radius-md); background: var(--card-bg); padding: 14px 16px; margin-bottom: 14px; }
.srv-head h3 { font-size: 18px; font-weight: 600; line-height: 1.35; margin: 8px 0 0; }
.srv-head .btn { white-space: nowrap; }
@media (max-width: 767px) { .srv-search { padding-left: 12px; padding-right: 12px; } }
`;
