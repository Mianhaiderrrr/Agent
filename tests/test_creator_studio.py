import unittest
from unittest import mock

import requests
from fastapi.testclient import TestClient

from app import creator_studio
from app.main import app


class CreatorStudioTests(unittest.TestCase):
    def reply(self, status, body):
        response = mock.Mock(status_code=status)
        response.json.return_value = body
        with mock.patch.object(requests.Session, "get", return_value=response):
            return creator_studio.check_creator_studio()

    def test_healthy(self):
        self.assertTrue(self.reply(200, {"status": "healthy"})["connected"])

    def test_wrong_reply(self):
        self.assertFalse(self.reply(200, {"status": "other"})["connected"])
        self.assertFalse(self.reply(500, {"status": "healthy"})["connected"])

    def test_service_down(self):
        with mock.patch.object(requests.Session, "get", side_effect=requests.ConnectionError):
            self.assertFalse(creator_studio.check_creator_studio()["connected"])

    def test_route_requires_login(self):
        client = TestClient(app, base_url="http://127.0.0.1")
        self.assertIn(client.get("/api/creatorstudio/health").status_code, (401, 403))
