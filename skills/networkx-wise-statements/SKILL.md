---
name: networkx-wise-statements
description: Download and locally archive Networkx s.r.o.'s monthly Wise bank statements from its Gmail notice and the signed-in Endre Chrome profile. Use for the monthly Wise statement run, a manual retry, or checking whether a given month has been archived.
---

# Networkx Wise havi kivonatok

A helyi Ollama- vagy MLX-ügynök és a futtatható Playwright-szekvencia használata a [helyi útmutatóban](references/playwright.md) található.

A havi naptári futás és a gépcserekor követendő telepítés leírása a [macOS útmutatóban](references/launchd.md) van. A helyi ütemezés közvetlenül a Playwright-futtatót használja.

## Előkészítés

Futtasd a skill könyvtárából a `scripts/wise_statement.py` segédprogramot Python 3.10+ és `pypdf==7.2.0` használatával. A helyi telepítésben az interpreter a skill valódi könyvtárát tartalmazó Git-tárolón belüli `.venv/bin/python`. A `period` parancs az előző, teljes hónapot adja meg Europe/Bratislava szerint, `YYYY-MM` és angol hónapnév formában. A kézi visszamenőleges futásnál add meg a kért időszakot `--month YYYY-MM` opcióval minden hívásnál, a parancs neve előtt.

A Networkx könyvelési mappájának helyi gyökere a `~/.config/networkx-wise/accounting-root` fájlban van. Az adott év számjegyeit fűzd hozzá az év mappájának eléréséhez. Az ismert gyökérben hozd létre az év mappáját, ha szükséges. A `scripts/wise_playwright.py --year-dir <év mappája> --month YYYY-MM status` ellenőrzi a már mentett fájlokat. A `NOT_ARCHIVED` hiányzó hónapot jelent. Jó eredménynél add meg a mentési mappát, más hibánál jelezd a konkrét akadályt.

## Gmail

- Keresd a személyes Gmail-kapcsolatban az adott hónap végét követő Wise-értesítőt. A keresés feltételei `from:noreply@wise.com subject:"Your monthly statement is ready to download" -in:spam -in:trash`. Automatikus futásnál a kézbesítés időszaka a futás naptári hónapja Europe/Bratislava szerint. Válogass a dátum szerint, majd olvasd el a találat törzsét.
- Csak a pontos tárgyú, `noreply@wise.com` feladójú és a törzsben a **Networkx s.r.o.** üzleti fiókját megnevező értesítőt használd. A több példányban szereplő azonos gombhivatkozás egy linknek számít. Ha eltérő célok egyeznek, állj meg.
- A letöltési gomb URL-jét stdin-en add a `link` parancsnak. A segéd ellenőrzi a Wise-domaint és a havi kivonat útvonalát, és eltávolítja a követési paramétereket. A levelet és az URL-t kezeld helyi, privát adatként. Hiányzó értesítőnél jelezd a hiányt.

## Meglévő Chrome-munkamenet

Használd a CUA meglévő **Endre** Chrome-profilját. Egy új lapon nyisd meg a `link` által visszaadott címet. Bejelentkezési vagy kétlépcsős azonosítási kérésnél hagyd meg a böngészőlapot a felhasználónak, és jelezd a szükséges kézi lépést.

A látható oldalon ellenőrizd a **Go to Your account page Networkx s.r.o.** linket, a **Statements from your schedule** címsort és a **Cancel monthly statement** gomb jelenlétét. Ezzel azonosítod a havi ütemezést. A szkript kizárólag a kiválasztott havi sor **Download** gombját kattintja.

```javascript
const monthLabel = "November 2026"; // A period parancs második mezője.
const account = tab.playwright.getByRole("link", {
  name: "Go to Your account page Networkx s.r.o.", exact: true,
});
const heading = tab.playwright.getByRole("heading", {
  name: "Statements from your schedule", exact: true,
});
const monthly = tab.playwright.getByRole("button", {
  name: "Cancel monthly statement", exact: true,
});
const label = tab.playwright.getByText(monthLabel, { exact: true });
const row = tab.playwright.locator("li").filter({ has: label });
const download = row.getByRole("button", { name: "Download", exact: true });
for (const locator of [account, heading, monthly, row, download]) {
  if (await locator.count() !== 1 || !(await locator.isVisible())) {
    throw new Error("A Networkx fiók, a havi lista vagy a hónap sora nem egyértelmű.");
  }
}
// A kattintás előtt készíts letöltési pillanatképet a shellben.
await download.click({ timeout: 5000 });
```

A kattintás előtt hozz létre egy privát átmeneti fájlt `mktemp`-pel, és futtasd a `wise_statement.py --month YYYY-MM snapshot <átmeneti fájl>` parancsot. A kattintás után futtasd a `wise_statement.py --month YYYY-MM --archive-root <év mappája>/Qn_bankok/Wise collect --snapshot <átmeneti fájl>` parancsot, majd töröld az átmeneti fájlt. A negyedévet a kivonat hónapja adja meg. Végül ellenőrizd az eredményt a `wise_playwright.py status` paranccsal az év és a hónap megadásával. A Chrome a `~/Downloads` mappába ment. A böngészőbővítmény letöltéseseménye elmaradhat, ezért a segéd az újonnan megjelent fájlt ellenőrzi. Csak akkor kattints újra, ha a böngésző egyértelműen sikertelennek jelzi a letöltést.

Kézi visszaállításkor egy ismert helyi Wise-fájl ellenőrzéséhez használd a `wise_playwright.py` segédet az év és a hónap megadásával, majd az `import --file <útvonal>` paranccsal.

## Helyi archívum

A segéd ellenőrzi a PDF-ek teljes havi időszakát, devizáját és a Networkx cégnevet, majd menti őket a `Networkx/YYYY/Qn_bankok/Wise/YYYY-MM/` mappába. Többdevizás ZIP esetén a PDF-ek külön fájlba kerülnek. A meglévő havi archívum ütközését jelzi. A kivonatok és az eredeti letöltés helyben maradnak. A beszámolóba az időszak, a devizák, a mappa és az esetleges hiba kerüljön.
