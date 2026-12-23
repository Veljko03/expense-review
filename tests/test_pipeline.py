"""Exercise the file boundary with synthetic claims and a scripted classifier."""

import csv
import io
import json
from contextlib import chdir, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from expenses.__main__ import run
from expenses.ai import Facts, ModelError
from expenses.documents import parse_invoice
from expenses.policy import Limits
from tests.test_documents import TEXT


class PipelineTests(TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(chdir(folder))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.output = Path("results.csv")
        self.limits = Limits(30, 80, 120, 200)
        self.model = Mock()
        self.facts = Facts(
            kinds=["meal", "meal"], purpose="business", client_meal=False, client_name=""
        )
        Path("claims.csv").write_text(
            "id,amount_eur,description,document\n"
            "b,14.75,Lunch </script><script>bad()</script>,copy.pdf\n"
            "a,14.75,Work lunch,original.pdf\n",
            encoding="utf-8",
        )
        self.enterContext(patch("expenses.__main__.load_invoice", return_value=parse_invoice(TEXT)))

    def test_holds_both_duplicates_in_input_order_and_escapes_the_report(self):
        self.model.classify.return_value = self.facts
        run(self.model, self.limits, self.output, report=True)
        with self.output.open(encoding="utf-8", newline="") as stream:
            rows = list(csv.DictReader(stream))
        self.assertEqual([r["id"] for r in rows], ["b", "a"])
        self.assertEqual([r["decision"] for r in rows], ["MANUAL_REVIEW"] * 2)
        self.assertIn("#a", rows[0]["reasoning"])
        self.assertIn("#b", rows[1]["reasoning"])
        html = Path("report.html").read_text(encoding="utf-8")
        self.assertNotIn("<script>bad()", html)
        data = json.loads(html.split('id="evidence">')[1].split("</script>")[0])
        self.assertEqual(data["rows"][0]["pdf"], "documents/copy.pdf")

    def test_outage_preserves_the_last_complete_output(self):
        self.output.write_text("previous complete result", encoding="utf-8")
        self.model.classify.side_effect = [self.facts, ModelError("outage")]
        with self.assertRaises(ModelError):
            run(self.model, self.limits, self.output, report=False)
        self.assertEqual(self.output.read_text(encoding="utf-8"), "previous complete result")
