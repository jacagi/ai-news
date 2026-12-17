from ainews import quotes
from ainews.quotes import Checker, find, html_to_text

PAGE = """<html><head><title>Nota</title><script>var a = "«no hay nada»";</script></head>
<body><p>La ministra afirmó: “No vamos a subir los impuestos a la clase media, y lo cumpliremos”.</p>
<p>La acción del Gobierno &amp; la tasa del 4,5&nbsp;%.</p></body></html>"""
URL = "https://www.hacienda.gob.es/nota"


def test_finds_the_quotations_worth_checking():
    text = ('Dijo «no vamos a subir los impuestos» y habló del plan «Vivienda Joven». '
            '"Es un día histórico", añadió. Repitió: «no vamos a subir los impuestos».')
    assert find(text) == ["no vamos a subir los impuestos", "Es un día histórico"]
    assert find('Un "texto partido\nen dos líneas" aquí') == []  # straight quotes stay within a line
    assert find("“tres palabras bastan” y «dos no»") == ["tres palabras bastan"]


def test_quotation_must_be_word_for_word_in_a_source():
    checker = Checker({URL: html_to_text(PAGE)})
    for quote in ("no vamos a subir los impuestos a la clase media",          # case and punctuation
                  "No vamos a SUBIR los impuestos (…) y lo cumpliremos",        # omitted words
                  "[El Gobierno] no vamos a subir los impuestos...",           # editor's words
                  "la accion del gobierno & la tasa del 4,5%"):                # accents and spacing
        assert checker.source_of(quote) == URL, quote
    for quote in ("no vamos a bajar los impuestos",
                  "no vamos a subir los impuestos a nadie",
                  "no hay nada"):                                              # only in a script
        assert checker.source_of(quote) is None, quote


def test_omitted_text_must_join_parts_of_one_source():
    checker = Checker({"a": "uno dos tres cuatro", "b": "cinco seis siete ocho"})
    assert checker.source_of("uno dos … cuatro") == "a"
    assert checker.source_of("uno dos tres … cinco seis siete") is None


def test_unverified_quotations_and_messages():
    checker = Checker({"a": "El presidente dijo que habrá presupuestos en 2027."})
    texts = ["Sánchez: «Habrá presupuestos en 2027»", "Añadió: «no habrá elecciones anticipadas este año»."]
    assert checker.unverified(texts) == ["no habrá elecciones anticipadas este año"]
    [problem] = quotes.problems(["x y z"], ["https://www.boe.es/a.pdf"])
    assert "«x y z»" in problem and "https://www.boe.es/a.pdf" in problem
    assert quotes.problems([]) == []


def test_page_text_leaves_out_scripts_and_decodes_entities():
    text = html_to_text(PAGE)
    assert "var a" not in text and "acción del Gobierno & la tasa" in text
