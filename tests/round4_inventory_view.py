"""Inventory projection displays only returned authorized stock."""
import copy
import unittest
from website.presentation.operations import staff_dashboard
from round4_staff_workboard_view import ident,sample

def stock(n,available,total=2,name="Radio"):
    return {"id":ident(n),"name":name,"available":available,"total":total}

def section(view,notice=None):
    return staff_dashboard(view,notice=notice).decode().split("<h2>Inventory</h2>",1)[1].split("</section>",1)[0]

class InventoryView(unittest.TestCase):
    def test_groups_counts_and_exact_references(self):
        view=sample();view["inventory"]=[stock(1,2),stock(5,0),stock(4,1),stock(3,0)]
        html=section(view)
        for label in ("Inventory records shown: 4","Exhausted (2 shown)","Partially checked out (1 shown)","Fully available (1 shown)"):
            self.assertIn(label,html)
        self.assertEqual([html.index(ident(n)) for n in (3,5,4,1)],sorted(html.index(ident(n)) for n in (3,5,4,1)))
        self.assertEqual(html.count("Radio ("),4)
    def test_global_limit_visible_at_inventory_even_with_notice(self):
        view=sample(True)
        html=section(view,"Previous result recorded")
        self.assertIn("Inventory records shown: 1",html)
        self.assertIn("Overall response limited; inventory completeness is not established.",html)
    def test_empty_projection_not_a_claim_about_stock(self):
        view=sample(True);view["inventory"]=[]
        html=section(view)
        self.assertIn("Inventory records shown: 0",html)
        self.assertIn("No inventory records returned for this role.",html)
        self.assertIn("inventory completeness is not established",html)
        view["truncated"]=False
        self.assertNotIn("Overall response limited",section(view))
    def test_escaped_labels_and_immutable_observation(self):
        view=sample();view["inventory"]=[stock(2,0,name="<radio>"),stock(1,2)]
        before=copy.deepcopy(view);html=section(view)
        self.assertIn("&lt;radio&gt; (0 of 2 available)",html)
        self.assertNotIn("<radio>",html)
        self.assertEqual(view,before)

if __name__=="__main__":unittest.main()
