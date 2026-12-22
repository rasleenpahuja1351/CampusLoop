/** A food emoji for a dish name, for thumbnails (the backend has no dish photos). */
const MAP: [RegExp, string][] = [
  [/waffle/i, "🧇"],
  [/pancake/i, "🥞"],
  [/tiramisu|cheesecake|red velvet|mousse|parfait/i, "🍰"],
  [/roll|wrap|kathi|frankie|shawarma/i, "🌯"],
  [/momo|dumpling|gyoza/i, "🥟"],
  [/biryani|pulao|rice|khichdi/i, "🍛"],
  [/thali|meal|combo/i, "🍱"],
  [/pizza/i, "🍕"],
  [/burger/i, "🍔"],
  [/noodle|maggi|chow|hakka|ramen|thukpa/i, "🍜"],
  [/dosa|uttapam|idli|vada/i, "🥞"],
  [/paratha|kulcha|naan|roti/i, "🫓"],
  [/chicken|tikka|kebab|tandoor/i, "🍗"],
  [/paneer|curry|masala|dal|makhani|chole|rajma|kadhai/i, "🍲"],
  [/salad|bowl|hummus|healthy/i, "🥗"],
  [/sandwich|toast/i, "🥪"],
  [/fries/i, "🍟"],
  [/brownie|cake|choco/i, "🍫"],
  [/gulab|jamun|sweet|kheer|halwa|dessert/i, "🍮"],
  [/ice ?cream|sundae/i, "🍨"],
  [/coffee|latte|cappuccino/i, "☕"],
  [/tea|chai/i, "🫖"],
  [/shake|smoothie|lassi|boba|juice/i, "🧋"],
  [/coke|cola|soda|drink|lime/i, "🥤"],
  [/fruit/i, "🍉"],
  [/egg|omelette/i, "🍳"],
  [/chaat|pani|bhel|samosa|tikki/i, "🥙"],
];

export function dishEmoji(name: string, fallback = "🍽️"): string {
  for (const [re, e] of MAP) if (re.test(name)) return e;
  return fallback;
}
