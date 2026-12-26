import unittest
from unittest.mock import patch

from app.project_intelligence import intelligence_report


class ProjectIntelligenceTests(unittest.TestCase):

    @patch("app.project_intelligence.cycle_report")
    @patch("app.project_intelligence.graph_report")
    @patch("app.project_intelligence.build_report")
    @patch("app.project_intelligence.get_index_status")
    def test_combines_existing_intelligence(
        self, index_mock, dependency_mock, graph_mock, cycles_mock
    ):
        index_mock.return_value = {
            "counts": {
                "files": 515,
                "chunks": 15512,
                "symbols": 5095,
                "imports": 833,
            }
        }
        dependency_mock.return_value = {
            "status": "ok",
            "confirmed_static_import_edges": 26,
        }
        graph_mock.return_value = {"status": "ok", "node_count": 515}
        cycles_mock.return_value = {"status": "ok", "cycle_count": 2}

        result = intelligence_report("test.sqlite3")

        self.assertEqual(result["status"], "ready")
        self.assertEqual(result["summary"]["indexed_files"], 515)
        self.assertEqual(result["summary"]["code_chunks"], 15512)
        self.assertEqual(result["summary"]["symbols"], 5095)
        self.assertEqual(result["summary"]["dependency_edges"], 26)
        self.assertEqual(result["summary"]["dependency_cycles"], 2)
        index_mock.assert_called_once_with("test.sqlite3")
        dependency_mock.assert_called_once_with("test.sqlite3")
        graph_mock.assert_called_once_with("test.sqlite3")
        cycles_mock.assert_called_once_with("test.sqlite3")

    @patch("app.project_intelligence.cycle_report")
    @patch("app.project_intelligence.graph_report")
    @patch("app.project_intelligence.build_report")
    @patch("app.project_intelligence.get_index_status")
    def test_reports_attention_when_index_is_empty(
        self, index_mock, dependency_mock, graph_mock, cycles_mock
    ):
        index_mock.return_value = {"counts": {"files": 0}}
        dependency_mock.return_value = {"status": "ok"}
        graph_mock.return_value = {"status": "ok"}
        cycles_mock.return_value = {"status": "ok"}

        result = intelligence_report("test.sqlite3")

        self.assertEqual(result["status"], "needs_attention")
        self.assertEqual(result["summary"]["indexed_files"], 0)

    @patch("app.project_intelligence.cycle_report")
    @patch("app.project_intelligence.graph_report")
    @patch("app.project_intelligence.build_report")
    @patch("app.project_intelligence.get_index_status")
    def test_reports_attention_when_dependency_analysis_fails(
        self, index_mock, dependency_mock, graph_mock, cycles_mock
    ):
        index_mock.return_value = {"counts": {"files": 10}}
        dependency_mock.return_value = {"status": "error"}
        graph_mock.return_value = {"status": "ok"}
        cycles_mock.return_value = {"status": "ok"}

        result = intelligence_report("test.sqlite3")

        self.assertEqual(result["status"], "needs_attention")


if __name__ == "__main__":
    unittest.main()