"""Seven days of made-up prices for three made-up shops.

Each entry: name on that shop's page, barcode, price text on day 1, then what changes on which day.
A change can be a new price text, or a dict with price, stock or gone.
"""
OUT = "out"

NORTHSIDE = [
    ("Tarnwick Gooseneck Kettle 1.0 L", "2000000000015", "$62.00", {4: "$59.90", 7: {"price": "$52.90", "was": "$59.90"}}),
    ("Tarnwick Gooseneck Kettle 600ml", "2000000000022", "$51.00", {}),
    ("SALE! OLVERA  HAND GRINDER", "2000000000039", "$74.50", {3: "$76.00"}),
    ("Olvera Electric Burr Grinder", "2000000000046", "$145.00", {7: "Call for price"}),
    ("Pell Pour-Over Dripper Size 2", "2000000000053", "$23.50", {}),
    ("Pell Paper Filters Size 2, Pack of 100", "2000000000060", "$6.90", {5: "$7.20"}),
    ("Tarnwick Coffee Scale with Timer", "2000000000077", "$36.00", {7: {"stock": OUT}}),
    ("Olvera French Press 1 L", "2000000000084", "$33.00", {}),
    ("Olvera French Press 1L", "2000000000084", "$33.00", {6: "$36.50"}),
    ("Tarnwick Espresso Machine Duo", "2000000000107", "$1,299.00", {}),
    ("Olvera Milk Frother", "2000000000114", "$31.00", {}),
    ("Pell Travel Mug 350 ml", "2000000000121", "$23.00", {7: "$2.30"}),
    ("Pell Enamel Cup 300 ml", "2000000000206", "$12.00", {}),
]

EUROPA = [
    ("Tarnwick Kettle, Gooseneck (1000 ml)", "", "56,00 €", {6: "54,50 €"}),
    ("Tarnwick Kettle, Gooseneck (600 ml)", "", "45,00 €", {}),
    ("Olvera Hand Grinder", "", "69,90 €", {}),
    ("Olvera Burr Grinder, Electric", "", "132,00 €", {5: "127,00 €"}),
    ("Pell Dripper Pour-Over V2 Size 2", "", "18,50 €", {}),
    ("Pell Glass Server 0,6 l", "", "24,00 €", {}),
    ("Tarnwick Espresso Machine Duo", "", "1.149,00 €", {7: "1.049,00 €"}),
    ("Olvera Milchaufschäumer", "", "25,00 €", {2: {"stock": OUT}, 7: {"stock": "in"}}),
    ("Pell Travel Mug 0.35 l", "", "22,50 €", {6: {"gone": True}}),
]

MILL_LANE = [
    ("Tarnwick Gooseneck Kettle 1 L", "2000000000015", "47.50", {}),
    ("Olvera Hand Grinder", "2000000000039", "58.00", {6: "61.00"}),
    ("Pell Pour-Over Dripper Size 2", "2000000000053", "17.00", {}),
    ("Pell Paper Filters Size 2 100 Pack", "2000000000060", "5.80", {7: "5.20"}),
    ("Tarnwick Coffee Scale with Timer", "2000000000077", "29.50", {}),
    ("Olvera French Press 1 L", "2000000000084", "26.00", {}),
    ("Pell Glass Server 600 ml", "2000000000091", "19.00", {}),
]


def on_day(products, day):
    """What the shop shows on that day."""
    for name, barcode, price, changes in products:
        shown = {"name": name, "barcode": barcode, "price": price, "was": "", "stock": "in"}
        for number in sorted(changes):
            if number <= day:
                change = changes[number]
                shown |= change if isinstance(change, dict) else {"price": change}
        if not shown.get("gone"):
            yield shown
