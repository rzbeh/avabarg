import unittest
from pathlib import Path

from avabarg.frontend import Frontend


class Reading(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.front = Frontend()

    def test_numbers(self):
        cases = {
            "۱٬۲۵۰٬۰۰۰ تومان": "یک میلیون و دویست و پنجاه هزار تومان",
            "۱۲٫۵٪": "دوازده ممیز پنج درصد",
            "ساعت ٠٨:٠٥": "ساعت هشت و پنج دقیقه",
            "۱۴۰۵/۰۲/۱۷": "هفدهم اردیبهشت سال هزار و چهارصد و پنج",
            "۳/۸/۱۴۰۳": "سوم آبان سال هزار و چهارصد و سه",
            "2024-03-21": "بیست و یکم مارس سال دو هزار و بیست و چهار",
            "۰۱۲۳": "صفر یک دو سه",
            "كتاب‌هاي من": "کتاب‌های من",
            "منفی ۰٫۰۷": "منفی صفر ممیز صفر هفت",
            "۵-۸": "پنج تا هشت",
            "‌تهران‌": "تهران",
        }
        for raw, expected in cases.items():
            self.assertEqual(self.front.call("normalize", raw), expected)
            self.assertEqual(self.front.call("normalize", expected), expected)

    def test_unsupported_inputs(self):
        import quickjs
        for text in ["", "؟", "22:88", "متن API", "۱۴۰۵/۱۳/۰۱", "۲۰۲۵/۰۲/۲۹"]:
            with self.assertRaises(quickjs.JSException):
                self.front.call("normalize", text)

    def test_override(self):
        import quickjs
        call = self.front.call
        with self.assertRaises(quickjs.JSException):
            call("dictionary", "تهران=Tehran")
        self.assertEqual(call("convert", "s/lam hale1 $oma"), ["salAm", "hAle1", "SomA"])
        d = call("dictionary", "هوشا=huSA")
        self.assertEqual(call("restore", ["هوشا"], ["huSe1"], d), ["huSAe1"])

    def test_all_words_planned_once(self):
        call = self.front.call
        raw = Path("docs/passage.txt").read_text(encoding="utf8")
        norm = call("normalize", raw)
        groups = call("phrases", norm)
        planned = [w for g in groups for w in g["words"]]
        import re
        self.assertEqual(planned, re.sub(r"[.،؟]", "", norm).split())
        words = ["p"+chr(97+i) for i in range(20)]
        chunks = call("plan", words, [3]*20, 0.34)
        self.assertEqual(" ".join(u["text"] for u in chunks), " ".join(words))
        self.assertTrue(all(len(u["text"].split())*3 <= 18 for u in chunks))

    def test_ezafe(self):
        ph = ["A", "b", "ce1", "d", "e", "f"]
        chunks = self.front.call("plan", ph, [4]*6, 0.16)
        self.assertTrue(any("ce d" in u["text"] for u in chunks))


if __name__ == "__main__":
    unittest.main()
