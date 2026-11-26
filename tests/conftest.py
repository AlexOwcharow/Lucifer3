import zlib

import pytest
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from lucifer3.pdf import save_png
from lucifer3.storage import Store


def make_pdf(path, pages=7, embedded=True):
    writer = PdfWriter()
    for index in range(pages):
        page = writer.add_blank_page(width=640, height=480)
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        resources = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        text = "Vorlesung Biologie" if index == 0 else f"Fachkonzept {index + 1}: Definition aus der Quelle."
        commands = f"BT /F1 18 Tf 40 400 Td ({text}) Tj ET\n"
        if embedded:
            image = DecodedStreamObject()
            image.set_data(zlib.compress(Image.new("RGB", (120, 80), "white").tobytes()))
            image.update({NameObject("/Type"): NameObject("/XObject"),
                          NameObject("/Subtype"): NameObject("/Image"),
                          NameObject("/Width"): NumberObject(120), NameObject("/Height"): NumberObject(80),
                          NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
                          NameObject("/BitsPerComponent"): NumberObject(8),
                          NameObject("/Filter"): NameObject("/FlateDecode")})
            resources[NameObject("/XObject")] = DictionaryObject({NameObject("/Im1"): writer._add_object(image)})
            commands += "q 240 0 0 160 40 100 cm /Im1 Do Q\n"
        page[NameObject("/Resources")] = resources
        stream = DecodedStreamObject()
        stream.set_data(commands.encode())
        page[NameObject("/Contents")] = writer._add_object(stream)
        page[NameObject("/MediaBox")] = ArrayObject([NumberObject(n) for n in (0, 0, 640, 480)])
    with path.open("wb") as f:
        writer.write(f)
    return path


@pytest.fixture
def pdf(tmp_path):
    return make_pdf(tmp_path / "lecture.pdf")


@pytest.fixture
def store(tmp_path):
    instance = Store(tmp_path / "project")
    instance.set_meta("uuid", "ab12" * 8)
    instance.set_meta("name", "Test Vorlesung")
    instance.set_meta("import_complete", True)
    yield instance
    instance.close()


def add_slide(store, sid, text=None, unchecked=False):
    path = save_png(store, Image.new("RGB", (400, 300), "white"), f"slide-{sid}")
    with store.transaction("fixture"):
        store.db.execute("INSERT INTO slides(id,text,render,title_state,skipped) VALUES (?,?,?,?,?)",
                         (sid, text if text is not None else f"Quelltext {sid}", path,
                          "unchecked" if unchecked else "content", int(sid == 1)))
        store.db.execute("INSERT INTO images(id,slide_id,path,kind) VALUES (?,?,?,'slide')",
                         (f"p{sid}-slide", sid, path))
    return path


def box(answer="Dendrit"):
    return {"x": 0.1, "y": 0.1, "w": 0.2, "h": 0.15,
            "question": "Welche Struktur des dargestellten Neurons ist rot verdeckt?",
            "answer": answer, "evidence": f"Sichtbare Beschriftung: {answer}"}
