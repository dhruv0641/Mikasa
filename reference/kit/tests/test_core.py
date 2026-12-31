import sys, pathlib, unittest, sqlite3, http.server, threading, json
root=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'bench'))
import run
class Replay(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        self.rfile.read(int(self.headers['Content-Length']))
        self.send_response(200)
        self.end_headers()
        for s in ['', '{"intent":', '"alarm"}']:
            self.wfile.write(('data: '+json.dumps({'choices':[{'delta':{'content':s}}]})+'\n\n').encode())
        self.wfile.write(b'data: [DONE]\n\n')
class Tests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript((root/'contracts/schema.sql').read_text())
    def test_budget(self):
        self.db.execute("insert into budget(month,cap) values('2026-12',50000)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("update budget set spent=49800,reserved=201")
    def test_duplicate(self):
        self.db.execute("insert into device values('d','k',NULL,1)")
        self.db.execute("insert into task values('t','d','app.open','req','digest','ready',1,0,1,NULL,0,NULL)")
        self.db.execute("insert into effect values('e','t',1,'hash','dispatched',NULL)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("insert into effect values('e2','t',1,'hash','dispatched',NULL)")
    def test_rights(self):
        self.db.execute("insert into source values('s',NULL,0,0,0,NULL)")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("insert into memory values('m','s','fact','ref','ref','active',1,NULL,NULL)")
    def test_stats(self):
        self.assertEqual(run.percentile([2,3,1]*20,95/100),3)
        self.assertIsNone(run.percentile([],0.95))
    def test_stream(self):
        with http.server.HTTPServer(('127.0.0.1',0),Replay) as srv:
            t=threading.Thread(target=srv.handle_request,daemon=True)
            t.start()
            r=run.one(run.CASES[0],srv.server_port,'mock')
            t.join(2)
            self.assertTrue(r['correct'])
            self.assertTrue(r['finish_ms']>=r['ttft_ms'])
if __name__=='__main__': unittest.main()
