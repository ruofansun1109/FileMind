"""All files are synthetic. No running Ollama, downloads or user files required."""

import base64
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend import analysis


class PreviewTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def test_encodings_and_bounded_read(self):
        for enc in ("utf-8", "utf-8-sig", "utf-16", "gb18030"):
            with self.subTest(enc=enc):
                path = self.root / "notes.md"
                text = "办公用品采购清单\n" * 14000
                path.write_bytes(text.encode(enc))
                result = analysis.extract(path)
                self.assertEqual(result["text"], text[:4000])
                self.assertEqual(result["thumbnail"], "")

    def test_skip_invalid_and_large_files(self):
        path = self.root / "too-big.jpg"
        with path.open("wb") as f:
            f.truncate(24 * 1024 * 1024 + 1)
        self.assertIn("24", analysis.extract(path)["note"])
        for name in ("a.docx", "b.txt", "c.jpg", "d.unknown"):
            path = self.root / name
            path.write_bytes(b"\x00\x01\x80")
            result = analysis.extract(path)
            self.assertFalse(result["text"] or result["thumbnail"])
            self.assertTrue(result["note"])
        self.assertTrue(analysis.extract(self.root / "missing.pdf")["note"])

    def test_thumbnail_limited_and_stripped(self):
        for fmt in ("PNG", "JPEG"):
            with self.subTest(fmt=fmt):
                path = self.root / f"pic.{fmt}"
                exif = Image.Exif()
                exif[270] = "private"
                Image.new("RGB", (1800, 900), "#5678af").save(path, exif=exif)
                content = analysis.extract(path)
                self.assertIn("1800", content["note"])
                data = base64.b64decode(content["thumbnail"].split(",")[1])
                with Image.open(io.BytesIO(data)) as image:
                    self.assertEqual(image.size, (768, 384))
                    self.assertEqual(image.format, "JPEG")
                    self.assertFalse(image.getexif())

    def test_docx_paragraphs_and_no_xml_entities(self):
        path = self.root / "a.docx"
        with ZipFile(path, "w") as z:
            z.writestr(
                "word/document.xml",
                '<w:document xmlns:w="urn:test"><w:p>'
                "<w:r><w:t>采购</w:t></w:r><w:r><w:t>清单</w:t></w:r></w:p>"
                "<w:p><w:t>办公用品</w:t></w:p></w:document>",
            )
        self.assertEqual(analysis.extract(path)["text"], "采购清单\n办公用品")
        with ZipFile(path, "w") as z:
            z.writestr(
                "word/document.xml", '<!DOCTYPE p [<!ENTITY a "do not read">]><p><t>&a;</t></p>'
            )
        self.assertFalse(analysis.extract(path)["text"])

    def test_xlsx_titles_shared_inline_and_values(self):
        path = self.root / "x.xlsx"
        with ZipFile(path, "w") as z:
            z.writestr(
                "xl/workbook.xml",
                '<workbook xmlns:r="urn:test"><sheet name="采购清单" r:id="r1"/>'
                '<sheet name="隐私" state="hidden" r:id="r2"/></workbook>',
            )
            z.writestr(
                "xl/_rels/workbook.xml.rels",
                "<Relationships>"
                '<Relationship Id="r1" Target="/xl/worksheets/sheet3.xml"/>'
                '<Relationship Id="r2" Target="worksheets/sheet1.xml"/></Relationships>',
            )
            z.writestr("xl/sharedStrings.xml", "<sst><si><t>电脑</t></si></sst>")
            z.writestr(
                "xl/worksheets/sheet3.xml",
                '<worksheet><row><c t="s"><v>0</v></c>'
                '<c t="inlineStr"><is><t>金额</t></is></c><c><v>328</v></c></row>'
                '<row hidden="1"><c><v>456</v></c></row></worksheet>',
            )
            z.writestr("xl/worksheets/sheet1.xml", "<row><c><v>789</v></c></row>")
        self.assertEqual(analysis.extract(path)["text"], "工作表：采购清单\n电脑 | 金额 | 328")

    def test_pdf_text_blank_and_encrypted(self):
        path = self.root / "invoice.pdf"
        writer = PdfWriter()
        page = writer.add_blank_page(width=300, height=400)
        writer.write(path)
        self.assertIn("扫描件", analysis.extract(path)["note"])
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 50 200 Td (Invoice 2025) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(stream)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page["/Resources"][NameObject("/Font")] = DictionaryObject({NameObject("/F1"): font})
        writer.write(path)
        self.assertEqual(analysis.extract(path)["text"], "Invoice 2025")
        writer.encrypt("test")
        writer.write(path)
        self.assertIn("加密", analysis.extract(path)["note"])


class OllamaTests(unittest.TestCase):
    tag = {"models": [{"name": "test-model:4b"}]}
    details = {"capabilities": ["completion", "vision"]}
    content = {"text": "采购清单 2025", "thumbnail": ""}
    path = Path("private") / "abc.PDF"
    options = ["工作", "财务"]

    def request(self, client, *, name="采购清单2025.pdf", folder="财务", content=None):
        suggestion = dict(name=name, folder=folder, reason="正文包含采购清单")
        client.side_effect = [
            self.tag,
            self.details,
            {"message": {"content": json.dumps(suggestion)}},
        ]
        return analysis.suggest(self.path, content or self.content, "test-model:4b", self.options)

    @patch("backend.analysis.http.client.HTTPConnection")
    def test_local_client_no_redirects_no_server(self, connect):
        connect.return_value.getresponse.return_value.status = 302
        self.assertEqual(analysis.models(), [])
        connect.assert_called_once_with("127.0.0.1", 11434, timeout=1.5)
        connect.return_value.request.side_effect = ConnectionRefusedError()
        self.assertEqual(analysis.models(), [])

    @patch("backend.analysis._ollama")
    def test_filter_remote_and_unknown_models(self, client):
        client.return_value = {
            "models": [
                {"name": "tiny"},
                {"name": "tiny"},
                {"model": "foo:cloud"},
                {"name": "foo:4b-cloud"},
                {"name": "alias", "remote_host": "other"},
                {"name": "alias2", "remote_model": "remote"},
                {"name": "https://example.test"},
            ]
        }
        self.assertEqual(analysis.models(), ["tiny"])
        with self.assertRaises(ValueError):
            analysis.suggest(self.path, self.content, "foo:cloud", self.options)
        for call in client.call_args_list:
            self.assertEqual(call.args, ("/api/tags",))

    @patch("backend.analysis._ollama")
    def test_recheck_model_metadata_before_content(self, client):
        client.side_effect = [self.tag, {"remote_host": "unexpected"}]
        with self.assertRaises(ValueError):
            analysis.suggest(self.path, self.content, "test-model:4b", self.options)
        self.assertEqual(client.call_count, 2)
        self.assertEqual(client.call_args.args, ("/api/show", {"model": "test-model:4b"}))

    @patch("backend.analysis._ollama")
    def test_local_suggestion_constrained_and_no_absolute_paths(self, client):
        result = self.request(client)
        self.assertEqual(result["name"], "采购清单2025.PDF")
        route, payload = client.call_args.args
        self.assertEqual(route, "/api/chat")
        self.assertFalse(payload["stream"])
        self.assertEqual(payload["format"]["properties"]["folder"]["enum"], self.options)
        self.assertNotIn("private", json.dumps(payload))
        self.assertEqual(self.request(client, name="采购单")["name"], "采购单.PDF")
        self.assertEqual(
            self.request(client, name="猜测", content={"text": ""})["name"], self.path.name
        )

    @patch("backend.analysis._ollama")
    def test_bad_suggestions_rejected(self, client):
        for name in ("A.png", "CON.pdf", "a.pdf.exe", "../file", "x\u202e.pdf", "金额999", "C:foo"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.request(client, name=name)
        with self.assertRaises(ValueError):
            self.request(client, folder="资料")
        client.side_effect = [self.tag, self.details, {"message": {"content": "invalid"}}]
        with self.assertRaises(ValueError):
            analysis.suggest(self.path, self.content, "test-model:4b", self.options)

    @patch("backend.analysis._ollama")
    def test_image_only_with_vision(self, client):
        image = {"text": "", "thumbnail": "data:image/jpeg;base64,Zm9v"}
        result = self.request(client, name="会议白板", content=image)
        self.assertEqual(result["name"], "会议白板.PDF")
        self.assertEqual(client.call_args.args[1]["messages"][1]["images"], ["Zm9v"])
        client.side_effect = [self.tag, {"capabilities": ["completion"]}]
        with self.assertRaisesRegex(ValueError, "视觉"):
            analysis.suggest(self.path, image, "test-model:4b", self.options)


if __name__ == "__main__":
    unittest.main()
