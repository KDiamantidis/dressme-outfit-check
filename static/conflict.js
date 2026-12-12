// Does a name or type the visitor gave a wardrobe piece clearly disagree with what the photo analysis saw?
// Only clear cases count: another kind of garment (a hoodie called "jeans"), or another colour group
// (black called "white"). Close ones never warn: top <-> outerwear, navy <-> blue, black <-> charcoal.
// Loaded by the page before app.js; also usable from Node (tests).
(function (root) {
  const TYPE_WORDS = {
    top: ["hoodie", "sweater", "sweatshirt", "jumper", "knit", "cardigan", "pullover", "t-shirt", "tee", "shirt",
      "blouse", "top", "turtleneck", "polo", "tank", "camisole", "button-up", "button-down"],
    bottom: ["jeans", "trousers", "pants", "chinos", "shorts", "skirt", "leggings", "joggers", "slacks"],
    dress: ["dress", "gown", "jumpsuit"],
    shoes: ["shoes", "shoe", "boots", "boot", "sneakers", "trainers", "heels", "pumps", "loafers", "sandals",
      "flats", "oxfords", "brogues", "high-tops", "mules"],
    outerwear: ["coat", "overcoat", "jacket", "blazer", "parka", "trench", "puffer", "anorak", "raincoat"],
    accessory: ["scarf", "hat", "beanie", "cap", "gloves", "belt", "bag", "watch", "necklace", "earrings",
      "satchel", "backpack", "clutch", "tie"],
  };
  const NEAR = { top: ["outerwear"], outerwear: ["top"] };
  const COLOR_GROUPS = [
    ["black", "charcoal", "jet", "onyx"], ["white", "cream", "ivory", "off-white", "ecru"], ["grey", "gray", "silver", "ash"],
    ["navy", "blue", "indigo", "denim", "teal", "turquoise", "cobalt"], ["brown", "tan", "camel", "beige", "khaki", "taupe", "chocolate", "cognac"],
    ["red", "burgundy", "maroon", "wine", "crimson"], ["pink", "coral", "rose", "fuchsia", "magenta"], ["green", "olive", "mint", "khaki-green", "emerald"],
    ["yellow", "mustard", "gold"], ["purple", "lilac", "lavender", "violet", "plum"], ["orange", "rust"],
  ];

  const words = (s) => String(s || "").toLowerCase().match(/[a-z][a-z-]*/g) || [];
  function typeOf(name) {
    const ws = words(name);
    for (let i = ws.length - 1; i >= 0; i--) { // the last garment word names the piece ("shirt dress" is a dress)
      for (const [type, list] of Object.entries(TYPE_WORDS)) if (list.includes(ws[i])) return type;
    }
    return "";
  }
  function colorGroup(text) {
    const ws = words(text);
    if (ws.some((w) => ["multicolor", "multicolour", "multi", "patterned", "print", "striped", "checked", "plaid"].includes(w))) return "";
    for (const w of ws) {
      const g = COLOR_GROUPS.findIndex((list) => list.includes(w));
      if (g >= 0) return g;
    }
    return "";
  }
  const near = (a, b) => a === b || (NEAR[a] || []).includes(b);

  // seen = { name, type, color } from the photo analysis. Returns "type", "name" or "" (no clear conflict).
  function photoConflict(seen, name, type) {
    if (!seen || !seen.type) return "";
    if (String(name || "").trim() === String(seen.name || "").trim() && (!type || type === seen.type)) return ""; // not edited
    if (type && !near(seen.type, type)) return "type";
    const named = typeOf(name);
    if (named && !near(seen.type, named)) return "name";
    const said = colorGroup(name);
    const fromName = colorGroup(seen.name);
    const saw = fromName !== "" ? fromName : colorGroup(seen.color); // the analysis's own name first
    if (said !== "" && saw !== "" && said !== saw) return "name";
    return "";
  }

  const api = { photoConflict, typeOf, colorGroup };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.dressmeConflict = api;
})(typeof globalThis !== "undefined" ? globalThis : this);
