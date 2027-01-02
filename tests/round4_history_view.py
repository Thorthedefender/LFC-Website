"""Attendee history gives the returned window and exact visible references."""
from types import SimpleNamespace
import unittest
from website.presentation.registration import account_page

FIRST="11111111-1111-4111-8111-111111111111"
SECOND="22222222-2222-4222-8222-222222222222"


def order(ref,state="confirmed"):
    return {"order_id":ref,"state":state,"total_minor":0}


def view(rows,limited=False,training=True):
    history={"orders":rows,"truncated":limited}
    session=SimpleNamespace(csrf="fixture",order_id=None,hold_ids=[],pending_hold_id=None)
    return account_page(session,history,{"tiers":[]},{"profile":None},
                        training_only=training).decode()


class HistoryWindow(unittest.TestCase):
    def test_explicit_limited_history(self):
        page=view([order(FIRST)],True)
        self.assertIn("Orders shown: 1",page)
        self.assertIn("Additional orders are omitted from this provider response.",page)

    def test_returned_order_preserved(self):
        page=view([order(SECOND),order(FIRST)])
        self.assertLess(page.index(SECOND),page.index(FIRST))
        self.assertIn("Orders shown: 2",page)

    def test_duplicate_status_order_reference(self):
        page=view([order(FIRST),order(SECOND)])
        for ref in (FIRST,SECOND):
            self.assertIn(f"Order reference: <code>{ref}</code>",page)
            self.assertIn(f'href="/attendee/orders/{ref}"',page)

    def test_empty_history(self):
        page=view([])
        self.assertIn("Orders shown: 0",page)
        self.assertIn("No orders yet.",page)
        self.assertNotIn("Additional orders are omitted",page)

    def test_pending_actions_unchanged(self):
        page=view([order(FIRST,"pending")],training=False)
        self.assertIn('action="/attendee/order-cancel"',page)
        self.assertIn(f'name="order_id" value="{FIRST}"',page)
        self.assertNotIn('action="/attendee/test-payment"',page)


if __name__=="__main__":unittest.main()
