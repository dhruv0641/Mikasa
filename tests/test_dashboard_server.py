import http.client
import threading
import unittest

from apps.dashboard.serve import create_server


class DashboardServerTests(unittest.TestCase):
    def test_refuses_non_loopback_bind(self):
        for host in ("0.0.0.0", "192.168.1.10", "localhost", "::1"):
            with self.subTest(host=host), self.assertRaises(ValueError):
                create_server(host=host, port=0)

    def test_serves_allowlisted_files_with_security_headers(self):
        server = create_server("127.0.0.1", 0)
        port = server.server_port
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=2)))

        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        self.addCleanup(conn.close)

        for path in ("/", "/index.html", "/app.js", "/styles.css"):
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read()
            self.assertEqual(resp.status, 200, path)
            self.assertGreater(len(body), 50, path)
            self.assertEqual(resp.getheader("X-Frame-Options"), "DENY")
            self.assertEqual(resp.getheader("X-Content-Type-Options"), "nosniff")
            self.assertEqual(resp.getheader("Referrer-Policy"), "no-referrer")
            self.assertEqual(resp.getheader("Cache-Control"), "no-store")
            csp = resp.getheader("Content-Security-Policy") or ""
            self.assertIn("frame-ancestors 'none'", csp)
            self.assertIn("object-src 'none'", csp)

        conn.request("GET", "/serve.py")
        resp = conn.getresponse()
        resp.read()
        self.assertEqual(resp.status, 404)

        conn.request("GET", "/../brain/policy.py")
        resp = conn.getresponse()
        resp.read()
        self.assertEqual(resp.status, 404)

        conn.request("HEAD", "/serve.py")
        resp = conn.getresponse()
        resp.read()
        self.assertEqual(resp.status, 404)

        with self.assertRaises(ValueError):
            create_server("127.0.0.1", 70000)


if __name__ == "__main__":
    unittest.main()
