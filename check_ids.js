// check_ids.js — verify every element ID used in JS exists in index.html
const fs = require("fs");
const js = fs.readFileSync("static/review.js", "utf8") + fs.readFileSync("static/board.js", "utf8");
const html = fs.readFileSync("templates/index.html", "utf8");

const ids = new Set();
for (const m of js.matchAll(/\$\("([A-Za-z0-9_-]+)"\)/g)) ids.add(m[1]);
for (const m of js.matchAll(/getElementById\("([A-Za-z0-9_-]+)"\)/g)) ids.add(m[1]);

const missing = [...ids].filter((id) => !html.includes(`id="${id}"`));
console.log("IDs used in JS:", ids.size);
console.log("Missing in HTML:", missing.length ? missing.join(", ") : "none");

// Check class names used by JS classList exist somewhere in CSS or HTML
const classes = new Set();
for (const m of js.matchAll(/classList\.(?:add|toggle|remove)\("([A-Za-z0-9_-]+)"/g)) classes.add(m[1]);
const css = fs.readFileSync("static/style.css", "utf8");
const missingCls = [...classes].filter((c) => !css.includes("." + c) && !html.includes(c));
console.log("Classes toggled by JS missing from CSS/HTML:", missingCls.length ? missingCls.join(", ") : "none");
