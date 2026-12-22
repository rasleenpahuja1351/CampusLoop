"""What Budieee knows about food: rough nutrition and taste notes per dish.

The menu data has no nutrition values, so these are ESTIMATES for one typical
Indian restaurant serving, and every screen that shows them must say so.

shortcut: a fixed table keyed by dish name; dishes outside it (live Swiggy menus)
get no nutrition or taste notes. Replace with a nutrition database when going live.
"""
from __future__ import annotations

import re
from functools import lru_cache

# name | kcal | protein g | carbs g | fibre g | tastes | good source of
_TABLE = """
Chicken Biryani|650|30|75|4|spicy savoury|iron
Mutton Biryani|720|32|75|4|spicy savoury|iron
Veg Biryani|520|12|85|7|spicy savoury|
Paneer Butter Masala|480|18|18|3|creamy buttery|calcium
Dal Makhani|380|16|40|10|creamy buttery comfort|iron
Butter Chicken|520|32|16|3|creamy buttery|iron
Kadhai Paneer|430|19|17|4|spicy smoky|calcium
Chole Kulche|560|18|85|13|tangy spicy|iron
Veg Thali|700|22|105|14|comfort savoury|iron
Chicken Thali|820|40|95|11|comfort savoury|iron
Rajma Chawal|520|18|90|13|comfort savoury|iron
Aloo Paratha|380|9|55|6|buttery comfort|
Paneer Paratha|430|16|50|5|buttery comfort|calcium
Tandoori Roti|120|4|24|3|smoky|
Butter Naan|300|8|48|2|buttery doughy|
Chicken Tikka|330|38|8|2|smoky spicy|iron
Paneer Tikka|380|22|12|3|smoky spicy|calcium
Jeera Rice|300|6|58|2|savoury|
Mix Veg|220|6|22|8|savoury fresh|vitamin_c
Lassi|220|7|34|0|sweet creamy|calcium
Gulab Jamun|300|5|48|1|sweet syrupy soft|
Egg Curry|330|18|12|3|spicy savoury|iron
Paneer Kathi Roll|430|17|48|4|savoury spicy|calcium
Paneer Tikka Wrap|460|19|48|4|smoky spicy|calcium
Chicken Kathi Roll|450|26|45|3|savoury spicy|iron
Egg Roll|380|14|42|3|savoury|iron
Double Egg Chicken Roll|560|34|46|3|savoury|iron
Aloo Tikki Roll|390|8|60|6|crispy tangy|
Mushroom Roll|350|10|46|5|savoury|
Mutton Seekh Roll|520|28|44|3|smoky spicy|iron
Veg Seekh Roll|370|10|50|6|smoky|
Chilli Paneer Roll|470|17|50|4|spicy tangy|calcium
Masala Fries|380|5|48|5|crispy tangy|
Cold Coffee|230|6|32|0|sweet creamy coffee|calcium
Coke|140|0|35|0|sweet fizzy|
Veg Momos (8 pcs)|320|9|52|4|savoury soft|
Chicken Momos (8 pcs)|370|22|46|3|savoury soft|iron
Paneer Momos (8 pcs)|390|16|48|3|savoury soft|calcium
Fried Veg Momos|450|9|54|4|crispy savoury|
Tandoori Momos|430|22|46|3|smoky spicy|iron
Kurkure Momos|480|10|56|4|crispy savoury|
Veg Thukpa|320|10|52|6|soupy comfort|vitamin_c
Chicken Thukpa|390|25|48|4|soupy comfort|iron
Chilli Momos|400|10|56|4|spicy tangy|
Hot Lemon Tea|40|0|10|0|tangy fresh|vitamin_c
Veg Hakka Noodles|430|11|68|5|savoury|
Chicken Hakka Noodles|500|26|62|4|savoury|iron
Veg Fried Rice|430|9|72|4|savoury|
Chicken Fried Rice|520|25|68|3|savoury|iron
Chilli Paneer|450|19|26|4|spicy tangy|calcium
Chilli Chicken|460|32|22|3|spicy tangy|iron
Veg Manchurian|360|9|42|6|tangy savoury|
Schezwan Noodles|460|11|72|5|spicy tangy|
Spring Rolls|330|7|42|4|crispy savoury|
Honey Chilli Potato|430|5|66|5|crispy sweet spicy|
Hot and Sour Soup|120|5|18|3|soupy spicy tangy|vitamin_c
Masala Dosa|390|9|62|6|crispy savoury|
Plain Dosa|250|6|45|3|crispy|
Mysore Masala Dosa|430|10|64|6|crispy spicy|
Idli Sambar|280|11|50|7|soft comfort tangy|iron
Medu Vada|320|10|34|6|crispy|iron
Uttapam|310|9|50|5|soft tangy|vitamin_c
Paneer Dosa|440|17|52|4|crispy savoury|calcium
Filter Coffee|90|3|12|0|coffee creamy|
Curd Rice|310|9|52|2|creamy tangy comfort|calcium
Chicken Chettinad|460|34|14|4|spicy smoky|iron
Egg Dosa|360|14|44|3|crispy savoury|iron
Margherita Pizza|700|28|88|6|cheesy tangy doughy|calcium
Farmhouse Pizza|760|30|92|9|cheesy fresh doughy|calcium
Paneer Tikka Pizza|850|36|92|7|cheesy smoky spicy doughy|calcium
Chicken Pepperoni Pizza|900|42|88|5|cheesy savoury doughy|calcium
Garlic Bread|350|10|42|3|cheesy buttery doughy|calcium
Cheese Burst Pizza|1050|40|95|6|cheesy creamy doughy|calcium
Pasta Arrabbiata|480|14|80|7|tangy spicy|
White Sauce Pasta|590|17|72|4|creamy cheesy|calcium
Choco Lava Cake|360|5|46|2|chocolate sweet soft|
Peri Peri Fries|390|5|48|5|crispy spicy|
Aloo Tikki Burger|380|9|56|5|crispy tangy|
Veg Cheese Burger|460|15|54|5|cheesy crispy|calcium
Chicken Burger|480|26|46|3|savoury|iron
Crispy Chicken Burger|560|27|52|3|crispy savoury|iron
Paneer Burger|510|20|52|4|cheesy crispy|calcium
French Fries|350|4|46|4|crispy salty|
Chicken Nuggets|320|18|22|1|crispy salty|
Oreo Shake|430|9|62|2|sweet creamy chocolate|calcium
Cold Coffee Brew|180|5|24|0|coffee creamy sweet|
Choco Brownie|400|5|50|3|chocolate sweet|
Masala Maggi Bowl|360|8|54|3|comfort spicy|
Cheese Maggi|450|14|55|3|comfort cheesy|calcium
Egg Maggi|440|17|54|3|comfort savoury|iron
Bread Omelette|350|18|28|2|comfort savoury|iron
Veg Sandwich|260|8|40|5|fresh|vitamin_c
Grilled Cheese Sandwich|380|15|36|3|cheesy buttery crispy|calcium
Paneer Sandwich|380|17|38|4|savoury|calcium
Chai|90|2|14|0|sweet comfort|
Samosa (2 pcs)|420|7|50|5|crispy spicy|
Pav Bhaji|480|12|70|10|buttery tangy spicy|vitamin_c
Quinoa Salad Bowl|360|13|52|9|fresh tangy|iron vitamin_c
Grilled Chicken Bowl|430|42|34|6|smoky fresh|iron
Paneer Protein Bowl|450|30|32|7|fresh savoury|calcium
Fruit Bowl|150|2|36|6|sweet fresh|vitamin_c
Smoothie|210|6|40|4|sweet fresh creamy|vitamin_c calcium
Sprouts Chaat|220|13|34|10|tangy fresh crispy|iron vitamin_c
Egg White Wrap|310|24|32|4|savoury fresh|
Hummus Platter|400|14|48|11|creamy fresh|iron
Belgian Waffle|380|7|52|2|sweet soft creamy doughy|
Chocolate Waffle|480|8|62|3|sweet chocolate soft doughy|
Strawberry Cream Waffle|430|7|58|3|sweet creamy fresh soft doughy|vitamin_c
Tiramisu Jar|360|7|38|1|sweet creamy coffee soft|calcium
Chocolate Truffle Cake|420|5|52|3|sweet chocolate creamy soft|
Red Velvet Cake|400|5|54|1|sweet creamy soft|
Blueberry Cheesecake|390|8|40|1|sweet creamy tangy|calcium
Chocolate Mousse|310|5|32|2|sweet chocolate creamy|
Banana Pancakes|360|9|58|4|sweet soft doughy buttery|
Greek Yogurt Parfait|240|14|32|4|sweet creamy fresh tangy|calcium
Oats|250|9|42|7|comfort|iron
Poha|270|6|48|3|comfort tangy|iron
Dal Chawal|450|15|78|9|comfort|iron
Roti Sabzi|400|12|62|9|comfort|
Cereal|220|7|40|3|sweet|calcium
Ice Cream|220|4|26|0|sweet creamy|calcium
Biscuits|180|2|26|1|sweet crispy|
Chips|270|3|26|2|crispy salty|
Boiled Eggs|150|13|1|0|savoury|
"""

FOODS: dict[str, dict] = {}
for _line in _TABLE.strip().splitlines():
    _n, _k, _p, _c, _f, _t, _r = _line.split("|")
    FOODS[_n] = {"name": _n, "kcal": int(_k), "protein": int(_p), "carbs": int(_c), "fibre": int(_f),
                 "tastes": frozenset(_t.split()), "rich": frozenset(_r.split())}

# Words that never identify a dish on their own
STOP = set("veg non a an the and or of with in on for to my some any mini combo pcs hot cold plain mix white double fried "
           "masala bowl grilled healthy protein jain late night indian hostel food fried platter house special red cream greek "
           "drink main light".split())


def stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def words(text: str) -> set[str]:
    return {stem(w) for w in re.findall(r"[a-z]+", text.lower()) if w not in STOP}


def base_name(name: str) -> str:
    return name.removeprefix("Mini ").removesuffix(" Combo")


@lru_cache(maxsize=4096)
def food(name: str) -> dict | None:
    """Estimated nutrition and tastes for a menu dish, scaled for the 'Mini' and 'Combo' variants."""
    f = FOODS.get(base_name(name))
    if not f:
        return None
    k = 0.65 if name.startswith("Mini ") else 1.3 if name.endswith(" Combo") else 1
    return {**f, **{n: round(f[n] * k) for n in ("kcal", "protein", "carbs", "fibre")}}


def recognise(text: str) -> dict | None:
    """Best guess at the food someone names in free text ('some pizza' -> Margherita Pizza)."""
    said = words(text)
    best = max(FOODS.values(), key=lambda f: (len(w := words(f["name"])) and (len(said & w), len(said & w) / len(w))) or (0, 0))
    return best if said & words(best["name"]) else None
