import hashlib
import http.server
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

from psu import config


class _Server(http.server.BaseHTTPRequestHandler):
    body = json.dumps({"downloadData": "x", "result": {"code": 0}}).encode()
    hits = []

    def do_GET(self):
        tag = '"' + hashlib.sha256(self.body).hexdigest() + '"'
        self.hits.append((self.path, self.headers.get("If-None-Match")))
        if self.path != "/launcher/datadownload":
            self.send_response(404), self.end_headers()
        elif self.headers.get("If-None-Match") == tag:
            self.send_response(304), self.send_header("ETag", tag), self.end_headers()
        else:
            self.send_response(200), self.send_header("ETag", tag), self.end_headers()
            self.wfile.write(self.body)

    def log_message(self, *a):
        pass


class ServerPatch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Server)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.env = mock.patch.dict(os.environ, {"LOCALAPPDATA": self.tmp.name, "PSU_PATCH": "", "PSU_NO_SERVER": "",
                                                "PSU_SERVER": f"http://127.0.0.1:{self.srv.server_port}"})
        self.env.start()
        config._FETCHED.clear()
        _Server.hits.clear()

    def tearDown(self):
        self.env.stop()
        self.srv.shutdown()
        self.srv.server_close()
        config._FETCHED.clear()
        self.tmp.cleanup()

    def test_downloads_then_only_revalidates(self):
        p = config.patch_path()
        self.assertEqual(open(p, "rb").read(), _Server.body)
        self.assertIn("downloaded", config.server_patch_status())
        self.assertEqual(config.patch_path(), p)  # once per run
        self.assertEqual(len(_Server.hits), 1)
        config.fetch_server_patch(force=True)
        self.assertIn("up to date", config.server_patch_status())
        self.assertIsNotNone(_Server.hits[-1][1])

    def test_server_down_keeps_the_cached_copy(self):
        p = config.patch_path()
        self.srv.shutdown()
        self.srv.server_close()
        config._FETCHED.clear()
        self.assertEqual(config.fetch_server_patch(timeout=3), p)
        self.assertIn("not reachable", config.server_patch_status())

    def test_address_from_the_launchers_stub_file(self):
        os.environ.pop("PSU_SERVER")
        with tempfile.TemporaryDirectory() as g:
            with open(os.path.join(g, config.STUB_INI), "w") as f:
                f.write("[stub]\nserver=203.0.113.9\nlog=0\n")
            with mock.patch.object(config, "game_dir", return_value=g):
                self.assertEqual(config.server_address(), "https://203.0.113.9:8443")


if __name__ == "__main__":
    unittest.main()
