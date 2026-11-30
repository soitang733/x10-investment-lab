from pathlib import Path
import tempfile
import unittest
from x10web.store import Store
from x10web import research_history as history


class ResearchHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'research.sqlite')

    def save(self,user=1,question='Giải thích dữ liệu FPT'):
        return history.save_result(self.store,user,'FPT',question,'Nội dung đã được nhà cung cấp trả về.',[])

    def test_history_and_clear_are_user_scoped(self):
        self.save(1);self.save(2,'Câu hỏi riêng của tài khoản hai')
        self.assertEqual(len(history.list_history(self.store,1)),1)
        self.assertNotIn('tài khoản hai',history.list_history(self.store,1)[0]['question'])
        self.assertEqual(history.clear_history(self.store,1),1)
        self.assertEqual(history.list_history(self.store,1),[])
        self.assertEqual(len(history.list_history(self.store,2)),1)

    def test_history_survives_restart_and_returns_latest_first(self):
        first=self.save(question='Câu thứ nhất');second=self.save(question='Câu thứ hai')
        reopened=Store(self.store.path)
        self.assertEqual([r['id'] for r in history.list_history(reopened,1)],[second,first])
        self.assertTrue(history.list_history(reopened,1)[0]['created_at'].endswith('+07:00'))

    def test_invalid_sources_are_removed_and_citation_numbers_preserved(self):
        sources=[{'id':4,'title':'Nguồn hợp lệ','url':'https://example.org/news?a=1'},
                 {'url':'javascript:alert(1)'},{'url':'https://name:password@example.org/'},{'url':'file:///private'},None]
        history.save_result(self.store,1,'FPT','Câu hỏi','Có thông tin [4].',sources)
        row=history.list_history(self.store,1)[0]
        self.assertEqual(row['sources'],[sources[0]])
        self.assertEqual(row['answer'],'Có thông tin [4].')

    def test_migrates_legacy_history_and_preserves_new_grounding(self):
        with self.store.db() as db:
            db.execute("""CREATE TABLE research_history(
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,
                ticker TEXT NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
                sources TEXT NOT NULL, created_at TEXT NOT NULL)""")
            db.execute("INSERT INTO research_history VALUES (1,1,'FPT','Câu cũ','Trả lời cũ','[]','2026-11-27')")
        grounding = {'signal_date': '2026-11-27', 'price_date': '2026-11-30',
                     'live_as_of': '2026-11-30T14:45:00+07:00'}
        history.save_result(self.store, 1, 'FPT', 'Câu mới', 'Trả lời mới', [], grounding=grounding)
        new, old = history.list_history(Store(self.store.path), 1)
        self.assertEqual(new['grounding'], grounding)
        self.assertEqual(old['answer'], 'Trả lời cũ')
        self.assertIsNone(old['grounding'])

    def test_retention_and_limit_do_not_touch_other_accounts(self):
        self.save(2)
        for i in range(53):self.save(question=f'Câu {i}')
        self.assertEqual(len(history.list_history(self.store,1,limit=999)),50)
        self.assertEqual(history.list_history(self.store,1,limit=1)[0]['question'],'Câu 52')
        self.assertEqual(len(history.list_history(self.store,2)),1)

    def test_empty_answers_and_invalid_inputs_are_not_saved(self):
        for ticker,question,answer in [('FPT','','answer'),('FPT','a'*1001,'answer'),('FPT','valid',''),('<script>','valid','answer')]:
            with self.assertRaises(ValueError):history.save_result(self.store,1,ticker,question,answer,[])
        self.assertEqual(history.list_history(self.store,1),[])


if __name__=='__main__':unittest.main()
