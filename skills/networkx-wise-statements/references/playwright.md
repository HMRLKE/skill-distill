# Helyi Playwright-futtatás

A havi, modell nélküli ütemezés és költöztetés leírása a [macOS útmutatóban](launchd.md) található.

A `browser/sequence.cjs` azonosítja a Networkx üzleti profilt, a havi ütemezést és az egyetlen, pontos hónaphoz tartozó Download gombot. A `wise_playwright.py` szervezi a letöltést, ellenőrzi a PDF-eket, és a számviteli év mappájában `Qn_bankok/Wise/YYYY-MM` szerint ment. A meglévő hónapokat ellenőrzi és kihagyja. A könyvelési mappák régebbi ZIP-jeit megőrzi.

## Telepítés

A Git-tároló gyökeréből futtasd. A Python-környezethez a `requirements-local.txt` tartozik.

```sh
npm --prefix skills/networkx-wise-statements/browser ci
skills/networkx-wise-statements/browser/node_modules/.bin/playwright install chromium --only-shell
npm --prefix skills/networkx-wise-statements/browser test
```

Élő futáskor a Playwright CLI az adott Chrome-profilhoz a hivatalos Playwright-bővítményen keresztül kapcsolódik. Válaszd az Endre profilt, ha a bővítmény kapcsolatot kér. A `--transport cdp` opció a Chrome-ban előzetesen engedélyezett DevTools-kapcsolatot használja. A link fájlja a Gmail-értesítőből ellenőrzött Wise-gombcímet vagy a feloldott Wise havi ütemezés címét tartalmazza. A böngésző a saját munkamenetével nyitja meg a Wise-t. Lejárt bejelentkezésnél a futás jelzi a kézi belépést. [Playwright CLI kapcsolódás](https://playwright.dev/agent-cli/commands/attach), [Playwright Chrome-bővítmény](https://chromewebstore.google.com/detail/playwright-extension/mmlmfjhmonkocbjadbfplnigmagldckm)

## Helyi modell használata

```sh
.venv/bin/python -m local_invoice.wise_agent \
  --backend ollama --model qwen3.5:4b \
  --year-dir "/útvonal/Networkx/2026" --month 2026-10 \
  --link-file "/privát/útvonal/wise-link.txt"
```

MLX-hez válaszd a `--backend mlx --model /telepített/checkpoint` opciókat. Az ügynök a kért hónapokra kap `live` és `status` műveletet, a link és a PDF tartalma a futtatóprogramnál marad. A Gmailből értesítőt a Codex-skill tud kiválasztani. A helyi ügynök ennek ellenőrzött linkjét használja. A telepített példányban az ellenőrzött ütemezési cím a `~/.config/networkx-wise/schedule-url`, a könyvelési gyökér a `~/.config/networkx-wise/accounting-root` fájlban van.

Modell nélkül ugyanaz a szekvencia közvetlenül futtatható.

```sh
.venv/bin/python skills/networkx-wise-statements/scripts/wise_playwright.py \
  --year-dir "/útvonal/Networkx/2026" --month 2026-10 \
  live --link-file "/privát/útvonal/wise-link.txt"
```

Több hónaphoz ismételd a `--month` opciót. A `status` visszaadja a helyi archívum útvonalát és a devizákat. Az `import --file` meglévő letöltést ellenőriz és rendez. A `replay --sources` forrásmappából veszi a valódi, korábbi Wise-csomagokat, és a Playwright saját headless tesztböngészőjében futtatja a szekvenciát. Az éles Wise-kapcsolat próbája külön ellenőrzés.

A skill-distill utolsó körében az Ollama Qwen3.5 4B és a natív MLX Qwen3.5 4B egyaránt három próbát teljesített. Mindegyik próba 11 hónap 33 PDF-jét állította elő és a futás végén státuszellenőrzéssel vizsgálta a mentést. Az élő Wise-fióknál a meglévő böngészővezérléssel két korábbi hónap friss letöltése sikerült.
