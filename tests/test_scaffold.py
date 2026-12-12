import pathlib, unittest
ROOT = pathlib.Path(__file__).resolve().parents[1]
class Scaffold(unittest.TestCase):
    def test_contract_and_readme(self):
        self.assertTrue((ROOT/'CONTRACT.md').exists())
        self.assertIn('Lighthouse', (ROOT/'README.md').read_text())
if __name__ == '__main__':
    unittest.main()
