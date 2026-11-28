import pathlib
import re
import sqlite3
import tempfile
import unittest
from io import BytesIO
from urllib.parse import urlencode
from wsgiref.util import setup_testing_defaults

from app import create_app, DEMO_PASSWORDS


class DashboardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = pathlib.Path(self.tmp.name, "kudos.sqlite3")
        self.app = create_app(self.db)

    def request(self, path="/", cookie="", form=None):
        environ = {}
        setup_testing_defaults(environ)
        environ["PATH_INFO"] = path
        environ["HTTP_COOKIE"] = cookie
        if form is not None:
            data = urlencode(form).encode()
            environ.update({"REQUEST_METHOD":"POST", "CONTENT_LENGTH":str(len(data)),
                            "CONTENT_TYPE":"application/x-www-form-urlencoded", "wsgi.input":BytesIO(data)})
        state = []
        body = b"".join(self.app(environ, lambda status, headers: state.extend((int(status[:3]),dict(headers))))).decode()
        return state[0], state[1], body

    def login(self, name):
        status, headers, _ = self.request("/login", form={"username":name,"password":DEMO_PASSWORDS[name]})
        self.assertEqual(status,303)
        cookie = headers["Set-Cookie"].split(";",1)[0]
        token = re.search(r"name='csrf' value='([^']+)", self.request(cookie=cookie)[2])[1]
        return cookie, token

    def test_shared_feed_and_persistence_and_escaping(self):
        author, token = self.login("arden")
        reader, _ = self.login("blair")
        message = "Thanks <strong>for reviewing</strong>!"
        self.assertEqual(self.request("/kudos",author,{"recipient":"2","message":message,"csrf":token})[0],303)
        body = self.request(cookie=reader)[2]
        self.assertIn("Arden Vale → Blair Hart",body)
        self.assertIn("Thanks &lt;strong&gt;for reviewing&lt;/strong&gt;!",body)
        self.assertNotIn(message,body)
        self.assertNotIn(message,self.request()[2])
        self.app = create_app(self.db)
        reader, _ = self.login("blair")
        self.assertIn("for reviewing",self.request(cookie=reader)[2])

    def test_admin_hide_and_delete(self):
        author, at = self.login("arden")
        admin, mt = self.login("casey")
        self.assertEqual(self.request("/kudos",author,{"recipient":"2","message":"Thank you!","csrf":at})[0],303)
        self.assertEqual(self.request("/hide",author,{"id":"1","csrf":at})[0],403)
        self.assertEqual(self.request("/delete",author,{"id":"1","csrf":at})[0],403)
        self.assertEqual(self.request("/hide",admin,{"id":"1","csrf":mt})[0],303)
        self.assertNotIn("Thank you!",self.request(cookie=author)[2])
        self.assertIn("Hidden from employee feed",self.request(cookie=admin)[2])
        self.assertEqual(self.request("/delete",admin,{"id":"1","csrf":mt})[0],303)
        self.assertNotIn("Thank you!",self.request(cookie=admin)[2])

    def test_validation_and_request_tokens(self):
        author, token = self.login("arden")
        for recipient, message in (("1","Thanks"),("999","Thanks"),("2","   "),("2","x"*281)):
            with self.subTest(recipient=recipient, length=len(message)):
                self.assertEqual(self.request("/kudos",author,{"recipient":recipient,"message":message,"csrf":token})[0],400)
        self.assertEqual(self.request("/kudos",author,{"recipient":"2","message":"Thanks"})[0],403)
        self.assertEqual(self.request("/kudos",form={"recipient":"2","message":"Thanks","csrf":token})[0],403)
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM kudos").fetchone()[0],0)


if __name__ == "__main__":
    unittest.main()
