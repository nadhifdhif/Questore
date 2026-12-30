"""Membaca .xlsx / .csv menjadi baris teks. Tidak menyentuh database."""

import csv
import io
import zipfile

from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException


class SpreadsheetError(Exception):
	"""Berkas tidak bisa dibaca; pesannya ditampilkan apa adanya ke pengguna."""


def read_rows(filename: str, content: bytes) -> list[tuple[int, list[str]]]:
	"""[(nomor baris di spreadsheet, [teks sel, ...]), ...] tanpa baris yang kosong seluruhnya."""
	extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
	if extension == "xlsx":
		rows = _read_xlsx(content)
	elif extension == "csv":
		rows = _read_csv(content)
	else:
		raise SpreadsheetError("Berkas harus .xlsx atau .csv. Di Excel: File > Save As > Excel Workbook (.xlsx).")
	return [(line, cells) for line, cells in rows if any(cell.strip() for cell in cells)]


def _read_xlsx(content: bytes):
	try:
		workbook = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
	except (zipfile.BadZipFile, InvalidFileException, KeyError, ValueError, OSError) as e:
		raise SpreadsheetError("Berkas Excel rusak atau dilindungi sandi. Buka lalu simpan ulang sebagai .xlsx.") from e

	try:
		sheet = next((s for s in workbook.worksheets if s.sheet_state == "visible"), None)
		if sheet is None:
			raise SpreadsheetError("Tidak ada sheet yang bisa dibaca di berkas ini.")
		sheet.reset_dimensions()  # sebagian aplikasi menulis ukuran sheet yang salah
		return [
			(line, [_to_text(value) for value in values])
			for line, values in enumerate(sheet.iter_rows(values_only=True), 1)
		]
	finally:
		workbook.close()


def _to_text(value) -> str:
	if value is None:
		return ""
	if isinstance(value, float) and value.is_integer():
		return str(int(value))
	return str(value)


def _read_csv(content: bytes):
	if content.startswith((b"\xff\xfe", b"\xfe\xff")):
		text = content.decode("utf-16", errors="replace")
	else:
		try:
			text = content.decode("utf-8-sig")
		except UnicodeDecodeError:
			text = content.decode("cp1252", errors="replace")

	first_line = text.lstrip().split("\n", 1)[0]
	delimiter = max(",;\t|", key=first_line.count)
	return list(enumerate(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter), 1))
