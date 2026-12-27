import unittest
from build_surge import DEST, SOURCES, convert, render


class Surge(unittest.TestCase):
    def test_artifacts(self):
        for name in SOURCES:
            self.assertEqual(render(name),(DEST/(name+'.list')).read_text())
        self.assertIn('DOMAIN-WILDCARD,*-aiplatform.googleapis.com',render('gemini'))
        self.assertIn('DOMAIN-WILDCARD,r*---sn-ni5?????.googlevideo.com',render('direct'))
        self.assertIn('(PROTOCOL,UDP),(DEST-PORT,443)',render('reject'))

    def test_no_silent_drops(self):
        with self.assertRaises(ValueError):
            convert('DOMAIN-REGEX,.*')
