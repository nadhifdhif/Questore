// Kartu FAQ dan saran penjualan milik satu produk.
// Dipakai bersama oleh form Produk dan halaman Cari FAQ.
frappe.provide("faq_app");

faq_app.TABS = {
	faq: {
		label: "FAQ",
		doctype: "FAQ",
		add: "Tambah FAQ",
		search: "Cari di dalam FAQ...",
		empty: "Belum ada FAQ untuk produk ini.",
	},
	up: {
		label: "Upselling",
		doctype: "Saran Penjualan",
		type: "Upselling",
		add: "Tambah saran",
		search: "Cari di dalam saran...",
		empty: "Belum ada saran upselling untuk produk ini.",
	},
	cross: {
		label: "Cross selling",
		doctype: "Saran Penjualan",
		type: "Cross Selling",
		add: "Tambah saran",
		search: "Cari di dalam saran...",
		empty: "Belum ada saran cross selling untuk produk ini.",
	},
};

faq_app.ProdukPanel = class ProdukPanel {
	constructor(parent, { open_product }) {
		this.open_product = open_product;
		this.entries = { faq: [], cross: [], up: [] };
		frappe.dom.set_style(faq_app.PANEL_CSS, "servolta-panel-style");
		this.$root = $(`<div class="srv-panel">
			<div class="srv-tabs" role="tablist"></div>
			<div class="srv-toolbar">
				<input type="search" class="form-control srv-filter" autocomplete="off">
				<button type="button" class="btn btn-default btn-sm" data-action="add"></button>
			</div>
			<div class="srv-list"></div>
		</div>`).appendTo($(parent).empty());
		this.$filter = this.$root.find(".srv-filter");
		this.$filter.on("input", () => this.render_list());
		this.$root.on("click", "[data-tab]", (e) => this.set_tab(e.currentTarget.dataset.tab));
		this.$root.on("click", "[data-action]", (e) => {
			const name = $(e.currentTarget).closest("[data-name]").attr("data-name");
			this[e.currentTarget.dataset.action](name);
		});
	}

	async show(sku) {
		if (sku !== this.sku) {
			this.sku = sku;
			this.entries = { faq: [], cross: [], up: [] };
			this.loaded = false;
			this.set_tab("faq");
		}
		await this.load();
	}

	async load() {
		const sku = this.sku;
		const fetch = (doctype, fields) =>
			frappe.xcall(
				"frappe.client.get_list",
				{ doctype, fields, filters: { product: sku }, order_by: "name asc", limit_page_length: 0 },
				"GET"
			);
		this.error = false;
		try {
			const [faqs, suggestions] = await Promise.all([
				fetch("FAQ", ["name", "question", "answer", "modified"]),
				fetch("Saran Penjualan", [
					"name",
					"suggestion_type",
					"target_product",
					"target_product.product_name as target_name",
					"pitch",
					"modified",
				]),
			]);
			if (sku !== this.sku) return; // pengguna sudah pindah produk
			this.entries = {
				faq: faqs,
				cross: suggestions.filter((s) => s.suggestion_type === faq_app.TABS.cross.type),
				up: suggestions.filter((s) => s.suggestion_type === faq_app.TABS.up.type),
			};
		} catch (e) {
			console.error(e);
			if (sku !== this.sku) return;
			this.error = true;
		}
		this.loaded = true;
		this.render();
	}

	set_tab(tab) {
		this.tab = tab;
		this.$filter.val("");
		this.render();
	}

	get current() {
		return faq_app.TABS[this.tab];
	}

	find(name) {
		return this.entries[this.tab].find((entry) => entry.name === name);
	}

	// ------------------------------------------------------------ tampilan

	render() {
		const tabs = Object.entries(faq_app.TABS).map(
			([key, { label }]) => `<button type="button" role="tab" class="srv-tab" data-tab="${key}"
				aria-selected="${key === this.tab}">${label}
				<span class="srv-count">${this.loaded ? this.entries[key].length : "…"}</span></button>`
		);
		this.$root.find(".srv-tabs").html(tabs.join(""));
		this.$filter.attr({ placeholder: this.current.search, "aria-label": this.current.search });
		this.$root
			.find(".srv-toolbar [data-action=add]")
			.html(`${frappe.utils.icon("plus", "sm")} ${this.current.add}`)
			.toggle(frappe.model.can_create(this.current.doctype));
		this.render_list();
	}

	render_list() {
		const $list = this.$root.find(".srv-list");
		if (!this.loaded) return $list.html('<p class="srv-empty">Memuat...</p>');
		if (this.error) {
			return $list.html(`<p class="srv-empty">Data gagal dimuat.
				<button type="button" class="btn btn-default btn-xs" data-action="load">Coba lagi</button></p>`);
		}

		const entries = this.entries[this.tab];
		const words = this.normalize(this.$filter.val()).split(" ").filter(Boolean);
		const shown = entries.filter((entry) => {
			const text = this.normalize(
				this.tab === "faq"
					? `${entry.question} ${entry.answer}`
					: `${entry.target_product} ${entry.target_name} ${entry.pitch || ""}`
			);
			return words.every((word) => text.includes(word));
		});

		if (!shown.length) {
			const message = entries.length ? "Tidak ada yang cocok dengan pencarian." : this.current.empty;
			return $list.html(`<p class="srv-empty">${message}</p>`);
		}
		$list.html(shown.map((entry) => this.card_html(entry)).join(""));
	}

	normalize(value) {
		return String(value || "")
			.toLowerCase()
			.replace(/\s+/g, " ")
			.trim();
	}

	card_html(entry) {
		const esc = frappe.utils.escape_html;
		const { doctype } = this.current;
		const button = (action, icon, label, style = "btn-default") =>
			`<button type="button" class="btn btn-sm ${style}" data-action="${action}">
				${frappe.utils.icon(icon, "sm")} ${label}</button>`;

		const body =
			this.tab === "faq"
				? `<h4 class="srv-title">${esc(entry.question)}</h4><p class="srv-text">${esc(entry.answer)}</p>`
				: `<button type="button" class="srv-target" data-action="open_target">
						<span class="srv-sku">${esc(entry.target_product)}</span>
						<span>${esc(entry.target_name || "")}</span></button>
					${entry.pitch ? `<p class="srv-text">${esc(entry.pitch)}</p>` : ""}`;

		const actions = [];
		if (frappe.model.can_write(doctype)) actions.push(button("edit", "edit", "Ubah"));
		if (frappe.model.can_delete(doctype)) actions.push(button("remove", "trash-2", "Hapus"));
		if (this.tab === "faq") actions.unshift(button("copy", "copy", "Salin jawaban", "btn-primary"));
		else if (entry.pitch) actions.unshift(button("copy", "copy", "Salin pesan", "btn-primary"));

		const updated = frappe.datetime
			.str_to_obj(entry.modified)
			.toLocaleDateString("id-ID", { day: "numeric", month: "short", year: "numeric" });

		return `<article class="srv-card" data-name="${esc(entry.name)}">${body}
			<footer class="srv-foot"><span class="text-muted">Diperbarui ${updated}</span>
				<div class="srv-actions">${actions.join("")}</div></footer></article>`;
	}

	// ---------------------------------------------------------------- aksi

	copy(name) {
		const entry = this.find(name);
		const faq = this.tab === "faq";
		frappe.utils.copy_to_clipboard(faq ? entry.answer : entry.pitch, faq ? "Jawaban disalin" : "Pesan disalin");
	}

	open_target(name) {
		this.open_product(this.find(name).target_product);
	}

	add() {
		const { doctype, type } = this.current;
		this.open_dialog({ doctype, product: this.sku, ...(type && { suggestion_type: type }) });
	}

	async edit(name) {
		// Diambil ulang supaya perubahan rekan lain tidak tertimpa diam-diam.
		this.open_dialog(await frappe.db.get_doc(this.current.doctype, name));
	}

	open_dialog(doc) {
		const fields =
			doc.doctype === "FAQ"
				? [
						{ fieldname: "question", label: "Pertanyaan", fieldtype: "Data", reqd: 1, length: 500 },
						{ fieldname: "answer", label: "Jawaban", fieldtype: "Long Text", reqd: 1 },
				  ]
				: [
						{
							fieldname: "target_product",
							label: "Produk yang ditawarkan",
							fieldtype: "Link",
							options: "Produk",
							reqd: 1,
							get_query: () => ({ filters: { name: ["!=", doc.product] } }),
						},
						{
							fieldname: "pitch",
							label: "Pesan untuk customer",
							fieldtype: "Small Text",
							description: "Opsional. Kalimat siap salin saat menawarkan produk ini.",
						},
				  ];
		const dialog = new frappe.ui.Dialog({
			title: doc.name ? `Ubah ${this.current.label}` : `Tambah ${this.current.label}`,
			size: "large",
			fields,
			primary_action_label: "Simpan",
			primary_action: async (values) => {
				dialog.disable_primary_action();
				try {
					const method = doc.name ? "frappe.client.save" : "frappe.client.insert";
					await frappe.xcall(method, { doc: { ...doc, ...values } });
				} catch {
					// Alasannya sudah ditampilkan Frappe; dialog tetap terbuka agar isian tidak hilang.
					dialog.enable_primary_action();
					return;
				}
				dialog.hide();
				frappe.show_alert({ message: "Tersimpan", indicator: "green" });
				this.load();
			},
		});
		dialog.set_values(doc);
		dialog.show();
	}

	remove(name) {
		const { doctype } = this.current;
		const entry = this.find(name);
		const label = frappe.utils.escape_html(entry.question || `${entry.target_product} ${entry.target_name || ""}`);
		frappe.confirm(`Hapus ini?<br><b>${label}</b>`, async () => {
			await frappe.xcall("frappe.client.delete", { doctype, name });
			frappe.show_alert({ message: "Dihapus", indicator: "green" });
			this.load();
		});
	}
};

faq_app.PANEL_CSS = `
.srv-panel { color: var(--text-color); padding-bottom: 16px; }
.srv-tabs { display: flex; gap: 20px; border-bottom: 1px solid var(--border-color); margin-bottom: 14px; overflow-x: auto; }
.srv-tab { background: none; border: 0; border-bottom: 2px solid transparent; padding: 8px 2px; color: var(--text-muted); font-weight: 500; white-space: nowrap; }
.srv-tab[aria-selected=true] { color: var(--text-color); border-bottom-color: var(--text-color); }
.srv-count { display: inline-block; min-width: 22px; padding: 0 6px; margin-left: 4px; border-radius: 10px; background: var(--subtle-fg); font-size: 12px; text-align: center; }
.srv-toolbar { display: flex; gap: 10px; justify-content: space-between; margin-bottom: 12px; }
.srv-toolbar .srv-filter { max-width: 340px; }
.srv-toolbar .btn { white-space: nowrap; }
.srv-list { display: grid; gap: 10px; }
.srv-card { border: 1px solid var(--border-color); border-radius: var(--border-radius-md); background: var(--card-bg); padding: 14px 16px; }
.srv-title { font-size: 15px; font-weight: 600; line-height: 1.4; margin: 0 0 6px; overflow-wrap: anywhere; }
.srv-text { white-space: pre-wrap; overflow-wrap: anywhere; line-height: 1.6; margin: 0; }
.srv-foot { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; justify-content: space-between; margin-top: 12px; font-size: 12px; }
.srv-actions { display: flex; flex-wrap: wrap; gap: 6px; }
.srv-sku { font-family: var(--font-family-monospace, monospace); font-size: 12px; font-weight: 600; border: 1px solid var(--border-color); border-radius: 4px; padding: 1px 6px; white-space: nowrap; }
.srv-target { display: flex; gap: 10px; align-items: baseline; text-align: left; background: none; border: 0; padding: 0; color: var(--text-color); font-weight: 600; }
.srv-target:hover { text-decoration: underline; }
.srv-target + .srv-text { margin-top: 6px; }
.srv-empty { color: var(--text-muted); text-align: center; padding: 28px 0; margin: 0; }
`;
