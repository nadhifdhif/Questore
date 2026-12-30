"""Jalankan: bench --site <situs> run-tests --doctype "Impor Excel" (butuh allow_tests; pakai situs uji)."""

import io

import frappe
from frappe.tests import IntegrationTestCase, UnitTestCase
from openpyxl import Workbook

from .analyzer import CHANGED, NEW, SAME, Existing, analyze, parse
from .reader import SpreadsheetError, read_rows

HEADER = ["SKU", "NAME", "QUESTION", "ANSWER", "CROSS", "UP", "SUGGEST NAME"]
PREFIXES = {"BRD", "MDL", "DSP", "PSU"}


def xlsx(*rows, header=HEADER) -> bytes:
	workbook = Workbook()
	for row in [header, *rows]:
		workbook.active.append(row)
	buffer = io.BytesIO()
	workbook.save(buffer)
	return buffer.getvalue()


def plan(*rows, existing=None, update=False, header=HEADER):
	records, _ignored = parse(read_rows("t.xlsx", xlsx(*rows, header=header)))
	return analyze(records, existing or Existing(), PREFIXES, update)


def messages(result, level="problem"):
	return [i["message"] for i in result.issues if i["level"] == level]


class TestAnalyzer(UnitTestCase):
	def test_repeated_sku_makes_one_product_and_many_faqs(self):
		result = plan(["BRD-0001", "Uno", "Ori?", "Clone"], ["BRD-0001", "Uno", "Garansi?", "14 hari"])
		self.assertEqual(result.products["BRD-0001"]["name"], "Uno")
		self.assertEqual((len(result.products), result.count("faqs")[NEW], result.issues), (1, 2, []))

	def test_sku_is_cleaned_and_variant_suffix_is_accepted(self):
		result = plan([" psu-0128\n", "Adaptor"], ["DSP-0041PK", "Layar"], ["MDL-0010M", "Modul"])
		self.assertEqual(set(result.products), {"PSU-0128", "DSP-0041PK", "MDL-0010M"})

	def test_bad_sku_is_reported_with_its_line(self):
		result = plan(["BRD-1", "a"], ["ZZZ-0001", "b"], ["", "c"], ["BRD-0001", "d"])
		self.assertEqual([i["line"] for i in result.issues], [2, 3, 4])
		self.assertEqual(set(result.products), {"BRD-0001"})

	def test_missing_name_uses_sku_and_can_be_completed_later(self):
		self.assertEqual(plan(["BRD-0001", "", "Ori?", "Ya"]).products["BRD-0001"]["name"], "BRD-0001")
		stored = Existing(products={"BRD-0001": "BRD-0001"})
		product = plan(["BRD-0001", "Uno"], existing=stored).products["BRD-0001"]
		self.assertEqual((product["name"], product["status"]), ("Uno", CHANGED))

	def test_conflicting_names_block_the_product(self):
		result = plan(["BRD-0001", "Uno", "Ori?", "Ya"], ["BRD-0001", "Mega"])
		self.assertEqual((result.products, result.faqs), ({}, []))
		self.assertIn("nama berbeda-beda", messages(result)[0])

	def test_existing_name_and_answer_are_only_replaced_on_request(self):
		stored = Existing(
			products={"BRD-0001": "Uno"},
			faqs={"BRD-0001": [{"name": "FAQ-1", "question": "Ori?", "answer": "Ya"}]},
		)
		row = ["BRD-0001", "Uno R3", "ORI", "Tidak"]
		kept = plan(row, existing=stored)
		self.assertEqual((kept.products["BRD-0001"]["status"], kept.faqs[0]["status"]), (SAME, SAME))
		self.assertEqual(len(messages(kept, "note")), 2)
		replaced = plan(row, existing=stored, update=True)
		self.assertEqual((replaced.products["BRD-0001"]["status"], replaced.faqs[0]["status"]), (CHANGED, CHANGED))
		self.assertEqual(replaced.faqs[0]["existing"], "FAQ-1")

	def test_same_question_twice(self):
		same = plan(["BRD-0001", "Uno", "Ori?", "Ya"], ["BRD-0001", "Uno", " ORI ", "Ya "])
		self.assertEqual((same.count("faqs")[NEW], messages(same)), (1, []))
		conflict = plan(["BRD-0001", "Uno", "Ori?", "Ya"], ["BRD-0001", "Uno", "ORI?", "Tidak"])
		self.assertEqual((conflict.faqs, len(messages(conflict))), ([], 2))

	def test_incomplete_or_unsafe_faq_is_reported(self):
		result = plan(
			["BRD-0001", "Uno", "Ori?", ""],
			["BRD-0001", "Uno", "", "Ya"],
			["BRD-0001", "Uno", "???", "Ya"],
			["BRD-0001", "Uno", "x" * 501, "Ya"],
			["BRD-0001", "Uno", "Library?", "#include <Wire.h>"],
			["BRD-0001", "Uno", "Suhu?", "< 50 derajat & aman"],
		)
		self.assertEqual([i["line"] for i in result.issues], [2, 3, 4, 5, 6])
		self.assertEqual([f["question"] for f in result.faqs], ["Suhu?"])

	def test_suggestions(self):
		result = plan(
			["BRD-0001", "Uno", "", "", "BRD-0002", "", "Mega"],
			["BRD-0001", "Uno", "", "", "BRD-0002", "", "Mega"],
			["BRD-0001", "Uno", "", "", "", "MDL-0001, MDL-0002 DAN MDL-0009", ""],
			["BRD-0001", "Uno", "", "", "BRD-0001", "", ""],
			["BRD-0001", "Uno", "", "", "Alternatif lain", "", ""],
			["MDL-0001", "A"],
			["MDL-0002", "B"],
		)
		found = {(s["target"], s["type"]) for s in result.suggestions}
		self.assertEqual(
			found, {("BRD-0002", "Cross Selling"), ("MDL-0001", "Upselling"), ("MDL-0002", "Upselling")}
		)
		self.assertEqual(result.products["BRD-0002"], {"name": "Mega", "status": NEW, "line": 2})
		self.assertEqual([i["line"] for i in result.issues], [4, 5, 6])

	def test_header_variants(self):
		result = plan(["Uno", "BRD-0001", "x"], header=["Nama Barang", "Kode", "Gudang"])
		self.assertEqual(result.products["BRD-0001"]["name"], "Uno")


class TestReader(UnitTestCase):
	def test_unusable_files_give_a_clear_error(self):
		cases = [
			("a.xls", b"x"),
			("a.xlsx", b"bukan excel"),
			("a.xlsx", xlsx()),
			("a.csv", b""),
			("a.csv", b"satu,dua\n1,2"),
			("a.csv", b"SKU,QUESTION\nBRD-0001,Ori"),
		]
		for filename, content in cases:
			with self.subTest(filename=filename, content=content[:20]), self.assertRaises(SpreadsheetError):
				parse(read_rows(filename, content))

	def test_csv_with_semicolon_and_multiline_cell(self):
		records, _ignored = parse(read_rows("a.csv", 'SKU;QUESTION;ANSWER\nBRD-0001;Ori?;"a\nb"\n'.encode()))
		self.assertEqual(records[0]["answer"], "a\nb")


class TestImporExcel(IntegrationTestCase):
	def make(self, *rows, update=0):
		file = frappe.get_doc(doctype="File", file_name="uji.xlsx", content=xlsx(*rows), is_private=1).insert()
		return frappe.get_doc(doctype="Impor Excel", file=file.file_url, update_existing=update).insert()

	def test_preview_writes_nothing_then_commit_then_reimport(self):
		rows = [
			["BRD-9901", "Uno Uji", "Ori?", "Baris 1\n\nBaris 2", "BRD-9902", "", "Mega Uji"],
			["BRD-9901", "Uno Uji", "Garansi?", "14 hari"],
		]
		doc = self.make(*rows)
		self.assertEqual((doc.product_count, doc.faq_count, doc.suggestion_count), (2, 2, 1))
		self.assertFalse(frappe.db.exists("Produk", "BRD-9901"))

		doc.commit()
		self.assertEqual(doc.status, "Selesai")
		self.assertEqual(frappe.db.get_value("Produk", "BRD-9902", "product_name"), "Mega Uji")
		answer = frappe.db.get_value("FAQ", {"product": "BRD-9901", "question": "Ori?"}, "answer")
		self.assertEqual(answer, "Baris 1\n\nBaris 2")
		self.assertRaises(frappe.ValidationError, doc.commit)

		again = self.make(*rows)
		self.assertEqual((again.product_count, again.faq_count, again.suggestion_count), (0, 0, 0))

		rows[1][3] = "30 hari"
		self.make(*rows, update=1).commit()
		answers = frappe.get_all("FAQ", {"product": "BRD-9901", "question": "Garansi?"}, pluck="answer")
		self.assertEqual(answers, ["30 hari"])

	def test_manual_entry_rules(self):
		frappe.get_doc(doctype="Produk", sku="brd-9903", product_name="A").insert()
		faq = {"doctype": "FAQ", "product": "BRD-9903", "question": "Ori?", "answer": "Ya"}
		frappe.get_doc(faq).insert()
		self.assertRaises(frappe.ValidationError, frappe.get_doc({**faq, "question": "ORI"}).insert)
		suggestion = {"doctype": "Saran Penjualan", "product": "BRD-9903", "target_product": "BRD-9903"}
		self.assertRaises(frappe.ValidationError, frappe.get_doc(suggestion).insert)
