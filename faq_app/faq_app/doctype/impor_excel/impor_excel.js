const KINDS = { products: __("Produk"), faqs: __("FAQ"), suggestions: __("Saran penjualan") };
const MAX_ISSUES_SHOWN = 300;

frappe.ui.form.on("Impor Excel", {
	setup(frm) {
		frm.set_df_property("file", "options", {
			restrictions: { allowed_file_types: [".xlsx", ".csv"], max_number_of_files: 1 },
		});
	},

	refresh(frm) {
		const done = frm.doc.status === "Selesai";
		frm.toggle_display("intro", frm.is_new());
		frm.get_field("intro").$wrapper.html(intro_html());
		frm.get_field("summary").$wrapper.html(summary_html(frm));
		frm.get_field("summary")
			.$wrapper.find("[data-action=download]")
			.on("click", () => download_issues(frm));

		if (frm.is_new()) return;
		if (done) {
			frm.disable_save();
			frm.page.set_primary_action(__("Impor Berkas Lain"), () => frappe.new_doc("Impor Excel"));
			frm.add_custom_button(__("Lihat FAQ"), () => frappe.set_route("List", "FAQ"));
			frm.add_custom_button(__("Lihat Produk"), () => frappe.set_route("List", "Produk"));
		} else if (!frm.is_dirty() && writes(frm)) {
			frm.page.set_primary_action(__("Simpan ke Database"), () => commit(frm));
		}
	},

	// Menyimpan dokumen = memeriksa berkas. Untuk dokumen lama, field Attach sudah menyimpan sendiri.
	file(frm) {
		if (frm.is_new() && frm.doc.file) setTimeout(() => frm.save(), 0);
	},

	// Setiap perubahan pilihan langsung diperiksa ulang supaya pratinjau selalu cocok.
	update_existing(frm) {
		if (!frm.is_new() && frm.doc.status !== "Selesai") frm.save();
	},
});

function result_of(frm) {
	try {
		return JSON.parse(frm.doc.result || "null");
	} catch {
		return null;
	}
}

function writes(frm) {
	const counts = Object.values(result_of(frm)?.counts || {});
	return counts.reduce((total, c) => total + c.new + c.changed, 0);
}

function commit(frm) {
	frappe.confirm(
		__("Simpan {0} data dari berkas ini? Baris yang bermasalah akan dilewati.", [writes(frm)]),
		() =>
			frm.call({ method: "commit", doc: frm.doc, freeze: true, freeze_message: __("Menyimpan data...") })
				.then((r) => {
					if (r.exc) return;
					frappe.show_alert({ message: __("Impor selesai"), indicator: "green" });
					return frm.reload_doc();
				})
	);
}

function download_issues(frm) {
	const rows = result_of(frm).issues.map((i) => [
		i.line,
		i.sku,
		i.level === "problem" ? "Tidak diimpor" : "Catatan",
		i.message,
	]);
	frappe.tools.downloadify([["Baris", "SKU", "Jenis", "Keterangan"], ...rows], null, `Catatan ${frm.doc.name}`);
}

function intro_html() {
	return `<div class="text-muted" style="margin-bottom: var(--margin-md)">
		<p>Unggah berkas FAQ Servolta apa adanya. Isinya langsung diperiksa, dan data baru masuk
		ke database setelah Anda menekan <b>Simpan ke Database</b>.</p>
		<p>Kolom yang dibaca: <code>SKU</code>, <code>NAME</code>, <code>QUESTION</code>, <code>ANSWER</code>,
		<code>CROSS</code>, <code>UP</code>, <code>SUGGEST NAME</code>. SKU boleh berulang di banyak baris,
		dan produk yang belum ada dibuat otomatis.</p>
	</div>`;
}

function summary_html(frm) {
	const result = result_of(frm);
	if (!result) return "";
	const done = frm.doc.status === "Selesai";
	const problems = result.issues.filter((i) => i.level === "problem");
	const notes = result.issues.filter((i) => i.level === "note");

	let message;
	if (done) message = ["green", "Impor selesai. Angka di bawah adalah data yang tersimpan."];
	else if (writes(frm)) message = ["blue", "Belum ada yang tersimpan. Periksa hasilnya, lalu klik Simpan ke Database."];
	else message = ["gray", "Tidak ada data baru di berkas ini. Semuanya sudah tersimpan atau perlu diperbaiki dulu."];

	const rows = Object.entries(KINDS)
		.map(([key, label]) => {
			const c = result.counts[key];
			return `<tr><td>${label}</td><td class="text-right"><b>${c.new}</b></td>
				<td class="text-right">${c.changed}</td><td class="text-right">${c.same}</td></tr>`;
		})
		.join("");

	const ignored = result.ignored_columns.length
		? `<p class="text-muted">Kolom yang tidak dikenal dan dilewati: ${frappe.utils.escape_html(
				result.ignored_columns.join(", ")
		  )}</p>`
		: "";

	return `
		<p><span class="indicator-pill ${message[0]}">${message[1]}</span></p>
		<table class="table table-bordered" style="max-width: 640px">
			<thead><tr><th>${frm.doc.total_rows} baris dibaca</th><th class="text-right">Baru</th>
				<th class="text-right">Diperbarui</th><th class="text-right">Sudah ada</th></tr></thead>
			<tbody>${rows}</tbody>
		</table>
		${ignored}
		${issues_html("Tidak diimpor, perlu diperbaiki di Excel", problems)}
		${issues_html("Catatan, tidak menghalangi impor", notes)}
		${
			result.issues.length
				? '<button type="button" class="btn btn-default btn-sm" data-action="download">Unduh daftar ini (CSV)</button>'
				: ""
		}`;
}

function issues_html(title, issues) {
	if (!issues.length) return "";
	const rows = issues
		.slice(0, MAX_ISSUES_SHOWN)
		.map(
			(i) => `<tr><td>${cint(i.line)}</td><td style="white-space: nowrap">${frappe.utils.escape_html(i.sku)}</td>
				<td>${frappe.utils.escape_html(i.message)}</td></tr>`
		)
		.join("");
	const more =
		issues.length > MAX_ISSUES_SHOWN
			? `<p class="text-muted">Ditampilkan ${MAX_ISSUES_SHOWN} pertama. Unduh CSV untuk daftar lengkap.</p>`
			: "";
	return `<h5>${title} (${issues.length})</h5>
		<div style="max-height: 360px; overflow: auto; margin-bottom: var(--margin-md)">
			<table class="table table-bordered" style="margin: 0">
				<thead><tr><th style="width: 70px">Baris</th><th style="width: 120px">SKU</th><th>Keterangan</th></tr></thead>
				<tbody>${rows}</tbody>
			</table>
		</div>${more}`;
}
