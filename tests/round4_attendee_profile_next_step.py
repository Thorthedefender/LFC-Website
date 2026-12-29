"""Synthetic attendee account prerequisite sequence, actual renderer."""
import unittest
from round4_ticket_quantity_views import page,tier,Page

def actions(result):
    return [a["action"] for t,a in Page(result).tags if t=="form"]

class AttendeeProfileSteps(unittest.TestCase):
    def test_new_attendee_has_profile_step_not_reserve(self):
        result=page([tier("Available ticket",2)],profile=False)
        self.assertIn(b"Create your event profile before reserving tickets.",result)
        self.assertIn("/attendee/profile",actions(result))
        self.assertNotIn("/attendee/reserve",actions(result))
        self.assertNotIn("/attendee/checkout",actions(result))
        self.assertNotIn("/attendee/new-cart",actions(result))

    def test_availability_remains_visible_before_profile(self):
        result=page([tier("Available ticket",2),tier("Unavailable ticket",0)],profile=False)
        self.assertIn(b"Available ticket",result)
        self.assertIn(b"2 remaining",result)
        self.assertIn(b"Currently no tickets available.",result)
        self.assertEqual(Page(result).quantities(),[])

    def test_after_profile_normal_cart_operations_visible(self):
        result=page([tier("Available ticket",2)],profile=True)
        self.assertIn("/attendee/reserve",actions(result))
        self.assertIn("/attendee/checkout",actions(result))
        self.assertIn("/attendee/new-cart",actions(result))
        self.assertEqual(Page(result).quantities(),[2])
        self.assertNotIn(b"Create your event profile before reserving tickets.",result)

    def test_no_prerequisite_suppression_of_signout_or_public_navigation(self):
        result=page([],profile=False)
        self.assertIn("/attendee/logout",actions(result))
        self.assertIn(b' href="/registration"',result)
        self.assertIn(b"No tickets currently listed.",result)
        self.assertIn(b"No orders yet.",result)
        self.assertNotIn("/attendee/new-cart",actions(result))

    def test_standard_fixture_same_prerequisite_without_clearing_prices(self):
        result=page([tier("Test ticket",4,1234)],training=False,profile=False)
        self.assertIn(b"$12.34 USD",result)
        self.assertNotIn("/attendee/reserve",actions(result))

if __name__=="__main__":
    unittest.main()
