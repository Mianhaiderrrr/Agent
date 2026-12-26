
import unittest
from app.local_security import _loopback_host

class LocalSecurityTests(unittest.TestCase):
    def test_localhost(self):
        self.assertTrue(_loopback_host("localhost:8765"))
    def test_ipv4_loopback(self):
        self.assertTrue(_loopback_host("127.0.0.1:8765"))
    def test_ipv6_loopback(self):
        self.assertTrue(_loopback_host("[::1]:8765"))
    def test_remote_rejected(self):
        self.assertFalse(_loopback_host("192.168.1.10:8765"))
    def test_invalid_rejected(self):
        self.assertFalse(_loopback_host("invalid host"))

if __name__ == "__main__":
    unittest.main()
