import { chromium } from "playwright-core";
const B = "http://localhost:3000", A = "http://localhost:8000/api/v1";
const browser = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 } });
const page = await ctx.newPage();
const errs = [];
page.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
page.on("pageerror", (e) => errs.push("PAGEERR " + e.message));
const shot = async (n, full=false) => { await page.waitForTimeout(1000); await page.screenshot({ path: `shots/${n}.png`, fullPage: full }); };
const as = async (u) => { await page.evaluate((u) => { localStorage.setItem("cl_user", u); window.dispatchEvent(new Event("cl-user")); }, u); };
const api = (p, u="rahul", m="GET", b) => fetch(A+p, { method: m, headers: { "X-Demo-User": u, "content-type": "application/json" }, body: b ? JSON.stringify(b) : undefined }).then(r => r.json());

await page.goto(B + "/account/"); await as("rahul"); await page.reload();
await page.waitForSelector("text=Demo clock"); await shot("acc-before");
await page.click("text=Jump to 9 PM"); await page.waitForSelector("text=deals live", { timeout: 30000 }); await shot("acc-after");
await page.goto(B + "/admin/"); await page.waitForSelector("text=Ops panel"); await shot("ops", true);
await page.goto(B + "/admin/models/"); await page.waitForSelector("text=Leftovers tonight"); await page.waitForTimeout(1500); await shot("models", true);
await as("priya");
await page.goto(B + "/"); await page.waitForSelector("text=What's the plan tonight?"); await shot("01-home-evening");
await page.goto(B + "/deals/"); await page.waitForSelector("text=OFF"); await shot("08-deals");
await page.click("text=Veg"); await page.waitForTimeout(1200); await shot("08b-deals-veg");
await page.click("text=All");
await page.locator("a[href*='/deals/checkout']").first().click();
await page.waitForSelector("text=Tonight's timeline"); await shot("09-checkout");
await page.click("text=/Add to .* Deal Window/"); await page.waitForTimeout(1500); await shot("09b-checkout-window");
await page.click("text=PLACE ORDER"); await page.waitForTimeout(2500); await shot("09c-checkout-paid");
// hostel window
await page.goto(B + "/windows/"); await page.waitForSelector("text=Fee drops as more join"); await shot("06-window");
const wins = await api("/windows", "priya");
const hw = wins.windows.find(w => !w.deal), dw = wins.windows.find(w => w.deal);
await api(`/admin/demo/bots?window_id=${hw.id}&n=6`, "rahul", "POST");
await page.waitForTimeout(4000); await shot("06b-window-live");
await page.click("text=/Join window & order|Order your food/"); await page.waitForSelector("text=Order from any restaurant"); await shot("06c-order-rest");
await page.locator("main button").first().click(); await page.waitForSelector("text=ADD");
await page.locator("button:has-text('ADD')").first().click(); await shot("06d-order-menu");
await page.click("text=PLACE ORDER"); await page.waitForTimeout(2500); await shot("06e-order-done");
// deal window
await api(`/admin/demo/bots?window_id=${dw.id}&n=12`, "rahul", "POST");
await page.goto(B + "/windows/?id=" + dw.id); await page.waitForSelector("text=More people, bigger discount"); await shot("11-deal-window");
// community
await page.goto(B + "/community/"); await page.waitForSelector("text=Popular tonight"); await shot("07-community");
await page.click("text=leaderboard"); await page.waitForTimeout(800); await shot("07b-leaderboard");
await page.click("text=tonight"); await page.click("text=+ Suggest"); await page.click("form button:has-text('Suggest')"); await page.waitForTimeout(1500); await shot("07c-suggest");
// party pack: party of 6 at Punjabi Dhaba
await as("rahul");
const p = await api("/party/plan", "rahul", "POST", { text: "Dinner for 6, ₹200 each" });
await api(`/party/${p.id}/choose`, "rahul", "POST", { restaurant_id: "r001" });
await api(`/party/${p.id}/join`, "priya", "POST", { consent_history: true });
await page.goto(B + "/party/pack/?id=" + p.id); await page.waitForSelector("text=Split on deal prices"); await shot("10-pack");
await page.click("text=Reserve for the group"); await page.waitForSelector("text=Who pays what"); await shot("10b-pack-bill");
await page.goto(B + "/j/NOPE12"); await page.waitForTimeout(2500); await shot("j-bad");
console.log("ERRORS", JSON.stringify(errs, null, 1));
await browser.close();
