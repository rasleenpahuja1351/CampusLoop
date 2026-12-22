import { chromium } from "playwright-core";
const B = "http://localhost:3000";
const browser = await chromium.launch({ executablePath: process.env.CHROME || "/usr/bin/google-chrome", args: ["--no-sandbox"] });
const ctx = await browser.newContext({ viewport: { width: 390, height: 844 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();
const errs = [];
page.on("console", (m) => { if (m.type() === "error") errs.push(m.text()); });
page.on("pageerror", (e) => errs.push("PAGEERR " + e.message));
const shot = async (n) => { await page.waitForTimeout(900); await page.screenshot({ path: `shots/${n}.png`, fullPage: false }); };
const as = async (u) => { await page.evaluate((u) => { localStorage.setItem("cl_user", u); window.dispatchEvent(new Event("cl-user")); }, u); };

await page.goto(B + "/"); await as("rahul"); await page.reload();
await page.waitForSelector("text=What's the plan tonight?"); await shot("01-home");
await page.click("text=Party Split");
await page.waitForSelector("text=CampusLoop Agent");
await page.fill("input", "Dinner for 4, ₹200 each, one veg person");
await page.click("button[aria-label=Send]");
await page.waitForSelector("text=BEST MATCH", { timeout: 30000 }); await shot("02-plan");
// follow-up chat
await page.fill("input", "make it ₹250 each");
await page.click("button[aria-label=Send]"); await page.waitForTimeout(2500); await shot("02b-plan-followup");
await page.click("text=/^Pick .* & invite$/");
await page.waitForSelector("text=Invite your friends"); await shot("03-invite");
const url = page.url(); const pid = new URL(url).searchParams.get("id");
const code = (await page.textContent("text=/swiggy.in\\/loop\\//")).split("/").pop();
console.log("party", pid, "code", code);
// priya joins via invite link
await as("priya");
await page.goto(B + "/j/" + code);
await page.waitForSelector("text=Join & see my 4 picks", { timeout: 15000 }); await shot("03b-join-landing");
await page.click("text=Join & see my 4 picks");
await page.waitForSelector("text=USUAL FAVOURITE", { timeout: 20000 }); await shot("04-picks-before");
await page.locator("button:has-text('ADD')").first().click();
await page.waitForTimeout(1500); await shot("04-picks");
// aman & sneha join and pick via API to fill the bill
for (const u of ["aman", "sneha"]) {
  await fetch(`http://localhost:8000/api/v1/party/${pid}/join`, { method: "POST", headers: { "X-Demo-User": u, "content-type": "application/json" }, body: JSON.stringify({ consent_history: true }) });
  const pk = await (await fetch(`http://localhost:8000/api/v1/party/${pid}/picks`, { headers: { "X-Demo-User": u } })).json();
  await fetch(`http://localhost:8000/api/v1/party/${pid}/pick`, { method: "POST", headers: { "X-Demo-User": u, "content-type": "application/json" }, body: JSON.stringify({ dish_id: pk.picks[0].dish_id }) });
}
await fetch(`http://localhost:8000/api/v1/party/${pid}/pick`, { method: "POST", headers: { "X-Demo-User": "rahul", "content-type": "application/json" }, body: JSON.stringify({ dish_id: "r001_d00" }) });
await page.click("text=VIEW GROUP CART");
await page.waitForSelector("text=Who pays what"); await shot("05-bill");
// others pay via API, then priya pays in UI
for (const u of ["rahul", "aman", "sneha"]) {
  const o = await (await fetch(`http://localhost:8000/api/v1/party/${pid}/pay`, { method: "POST", headers: { "X-Demo-User": u } })).json();
  await fetch(`http://localhost:8000/api/v1/payments/${o.razorpay_order_id}/demo-paid`, { method: "POST", headers: { "X-Demo-User": u } });
}
await page.waitForTimeout(4000); await shot("05b-bill-live-3paid");
await page.click("text=PAY VIA UPI");
await page.waitForTimeout(2500); await shot("05c-bill-paid");
await as("rahul"); await page.waitForTimeout(1500);
await page.waitForSelector("text=/Order confirmed|Food is being prepared|Order placed/"); await shot("05d-ordered");
// invite as host
await page.goto(B + "/party/invite/?id=" + pid); await page.waitForSelector("text=Members"); await shot("03c-invite-full");
console.log("ERRORS", JSON.stringify(errs, null, 1));
await browser.close();
