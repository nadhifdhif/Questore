"""Pembersih teks bersama. Aturannya mengikuti importir Servolta (Laravel)."""

import re

from frappe.utils.html_utils import sanitize_html

ZERO_WIDTH = re.compile("[\u200b\u200c\u2060\ufeff]")


def clean_text(value) -> str:
	"""Satu baris: spasi, tab, baris baru, dan NBSP berlebih menjadi satu spasi."""
	return re.sub(r"\s+", " ", ZERO_WIDTH.sub("", str(value or ""))).strip()


def clean_multiline(value) -> str:
	"""Format baris dipertahankan; spasi di ujung baris dan baris kosong beruntun dirapikan."""
	value = ZERO_WIDTH.sub("", str(value or "")).replace("\u00a0", " ")
	value = value.replace("\r\n", "\n").replace("\r", "\n")
	value = "\n".join(line.rstrip() for line in value.split("\n")).strip()
	return re.sub(r"\n{3,}", "\n\n", value)


def question_key(value) -> str:
	"""Kunci pembanding pertanyaan: huruf besar-kecil, spasi, dan tanda baca diabaikan."""
	return re.sub(r"[\W_]+", "", str(value or "").lower())


def answer_key(value) -> str:
	"""Kunci pembanding jawaban: hanya perbedaan spasi dan baris baru yang diabaikan."""
	return clean_text(value)


def markup_problem(value) -> str | None:
	"""Frappe membuang teks berbentuk tag HTML (mis. <Wire.h>) saat menyimpan.

	Lebih baik ditolak dengan pesan jelas daripada isinya hilang diam-diam.
	"""
	if value and sanitize_html(value) != value:
		return "Ada teks di antara tanda < dan > yang akan terhapus saat disimpan. Hapus tanda itu dulu."
	return None
