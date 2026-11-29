"""Alert rule controls never change financial units or cross user boundaries."""
from pathlib import Path
import tempfile
import unittest

from x10web import alert_rules
from x10web.store import Store


class AlertRuleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Store(Path(self.temp.name)/'rules.sqlite')
        self.store.watch(1,'FPT',True)

    def test_stock_watchlist_precondition_is_atomic_and_user_scoped(self):
        for uid,ticker in [(1,'SSI'),(2,'FPT')]:
            with self.assertRaises(ValueError):alert_rules.save_rule(self.store,uid,ticker,'price_above',50000)
        self.assertEqual(alert_rules.list_rules(self.store,1),[])

    def test_thresholds_remain_fractions_and_edits_keep_paused_state(self):
        alert_rules.save_rule(self.store,1,'FPT','relative_spread_above',.01)
        alert_rules.set_enabled(self.store,1,'FPT','relative_spread_above',False)
        alert_rules.save_rule(self.store,1,'FPT','relative_spread_above',.02)
        row=alert_rules.list_rules(self.store,1)[0]
        self.assertEqual(row['threshold'],.02);self.assertFalse(row['enabled'])
        self.assertEqual(alert_rules.active_rules(self.store),[])
        alert_rules.set_enabled(self.store,1,'FPT','relative_spread_above',True)
        self.assertEqual(len(alert_rules.active_rules(self.store)),1)

    def test_toggle_delete_and_list_cannot_change_another_users_rule(self):
        alert_rules.save_rule(self.store,1,'FPT','price_above',50000)
        self.assertFalse(alert_rules.set_enabled(self.store,2,'FPT','price_above',False))
        self.assertFalse(alert_rules.delete_rule(self.store,2,'FPT','price_above'))
        self.assertEqual(alert_rules.list_rules(self.store,2),[])
        self.assertEqual(len(alert_rules.active_rules(self.store)),1)

    def test_pause_is_durable_and_legacy_rules_default_to_enabled(self):
        with self.store.db() as db:db.execute('INSERT INTO alert_rules VALUES(?,?,?,?)',(1,'FPT','obi_above',.5))
        self.assertTrue(alert_rules.list_rules(self.store,1)[0]['enabled'])
        alert_rules.set_enabled(self.store,1,'FPT','obi_above',False)
        reopened=Store(self.store.path)
        self.assertFalse(alert_rules.list_rules(reopened,1)[0]['enabled'])

    def test_basis_does_not_need_stock_watchlist_and_delete_resets_pause(self):
        alert_rules.save_rule(self.store,1,'41I1TEST','basis_abs_pct_above',.01)
        alert_rules.set_enabled(self.store,1,'41I1TEST','basis_abs_pct_above',False)
        self.assertTrue(alert_rules.delete_rule(self.store,1,'41I1TEST','basis_abs_pct_above'))
        alert_rules.save_rule(self.store,1,'41I1TEST','basis_abs_pct_above',.01)
        self.assertTrue(alert_rules.list_rules(self.store,1)[0]['enabled'])

    def test_validation_and_removed_watchlist_prevent_active_alert(self):
        for kind,value in [('obi_above',1.1),('obi_below',-1.1),('price_above',-1),('other',1),('price_above',float('nan'))]:
            with self.assertRaises(ValueError):alert_rules.save_rule(self.store,1,'FPT',kind,value)
        alert_rules.save_rule(self.store,1,'FPT','price_above',50000)
        self.store.watch(1,'FPT',False)
        self.assertFalse(alert_rules.list_rules(self.store,1)[0]['watchlist_ready'])
        self.assertEqual(alert_rules.active_rules(self.store),[])


if __name__=='__main__':unittest.main()
